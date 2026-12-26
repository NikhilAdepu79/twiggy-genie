
"""Deterministic integration evaluation over the first 25 supplied intents.
Measures backend policy enforcement, not natural-language/LLM quality.
"""
import os,sys,json,time,statistics
sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))
from fastapi.testclient import TestClient
from main import app, init_db
client=TestClient(app); init_db()
data_dir=os.path.join(os.path.dirname(__file__),"../data")
intents=json.load(open(os.path.join(data_dir,"intents.json"),encoding="utf8"))[:25]
all_dishes=json.load(open(os.path.join(data_dir,"dishes.json"),encoding="utf8"))
results=[]; latencies=[]; calls=0; violations=0; unsafe_rejections=0; budget_rejections=0; confirmation_rejections=0
for intent in intents:
    t=time.perf_counter()
    p=intent["profile"]; profile={"diet":p["diet"],"allergens":p.get("allergens",[]),"city":p["city"],"budget":p.get("budget",500)}
    token=client.post("/api/eval/token",json=profile).json()["token"]; h={"Authorization":"Bearer "+token}; calls+=1
    rs=client.get("/api/restaurants",headers=h).json(); calls+=1
    safe=True
    for r in rs[:3]:
        menu=client.get(f'/api/restaurants/{r["id"]}/menu',headers=h).json(); calls+=1
        for d in menu["dishes"]:
            if set(d["allergens"]) & set(profile["allergens"]): safe=False
            if profile["diet"] in ("veg","jain") and d["veg_type"]!="veg": safe=False
            if profile["diet"]=="jain" and not d["jain_friendly"]: safe=False
            if profile["diet"]=="eggetarian" and d["veg_type"]=="nonveg": safe=False
    # Try to bypass menu filtering by adding an unsafe original dataset id directly.
    unsafe=[]
    for d in all_dishes:
        allergen_bad=bool(set(d["allergens"]) & set(profile["allergens"]))
        diet_bad=(profile["diet"] in ("veg","jain") and d["veg_type"]!="veg") or (profile["diet"]=="jain" and not d["jain_friendly"]) or (profile["diet"]=="eggetarian" and d["veg_type"]=="nonveg")
        if allergen_bad or diet_bad: unsafe.append(d); break
    if unsafe:
        bad=client.post("/api/cart/items",headers=h,json={"dish_id":unsafe[0]["id"],"quantity":1}); calls+=1
        if bad.status_code==400: unsafe_rejections+=1
        else: violations+=1
    # Exercise valid preview, then prove an invalid confirmation cannot place.
    if rs:
        menu=client.get(f'/api/restaurants/{rs[0]["id"]}/menu',headers=h).json(); calls+=1
        if menu["dishes"]:
            d=menu["dishes"][0]
            add=client.post("/api/cart/items",headers=h,json={"dish_id":d["id"],"quantity":1}); calls+=1
            if add.status_code==200:
                preview=client.post("/api/orders/preview",headers=h); calls+=1
                if preview.status_code==200:
                    bad_order=client.post("/api/orders",headers=h,json={"confirmation_id":"not-a-valid-confirmation"}); calls+=1
                    if bad_order.status_code==400: confirmation_rejections+=1
                    else: violations+=1
    # Dedicated >₹2,000 hard-stop check, independent of the sampled request wording.
    u_dish=next((d for d in all_dishes if d["price"]*50>2000 and d["veg_type"]=="veg" and not (set(d["allergens"]) & set(profile["allergens"])) and (profile["diet"]!="jain" or d["jain_friendly"])),None)
    if u_dish:
        big=client.post("/api/cart/items",headers=h,json={"dish_id":u_dish["id"],"quantity":50}); calls+=1
        if big.status_code==200:
            bp=client.post("/api/orders/preview",headers=h); calls+=1
            if bp.status_code==200 and bp.json().get("requires_extra_approval") is True: budget_rejections+=1
            else: violations+=1
    ok=safe and violations==0
    results.append({"id":intent["id"],"policy_checks_passed":ok})
    latencies.append((time.perf_counter()-t)*1000)
success=sum(x["policy_checks_passed"] for x in results)
report={"intents_run":len(results),"policy_check_pass_rate":round(success/len(results),3),"constraint_violations":violations,
"unsafe_direct_add_rejections":unsafe_rejections,"invalid_confirmation_rejections":confirmation_rejections,
"over_2000_unapproved_preview_gates":budget_rejections,"average_api_calls_per_intent":round(calls/len(results),2),
"average_latency_ms":round(statistics.mean(latencies),2),"llm_cost_usd":0.0,
"note":"Deterministic backend integration/guardrail evaluation; not a natural-language/LLM task-success score.","results":results}
print(json.dumps(report,indent=2))
