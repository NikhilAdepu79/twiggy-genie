
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
from fastapi.testclient import TestClient

def client_for(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB", str(tmp_path / "test.db"))
    main.init_db()
    return TestClient(main.app)

def make_user(client, diet="veg", allergens=None, city="Hyderabad"):
    r=client.post("/api/eval/token",json={"diet":diet,"allergens":allergens or [],"city":city,"budget":500})
    assert r.status_code==200
    return {"Authorization":"Bearer "+r.json()["token"]}

def test_eval_token_and_user_isolation(tmp_path,monkeypatch):
    c=client_for(tmp_path,monkeypatch)
    h1=make_user(c); h2=make_user(c)
    assert c.get("/api/cart",headers=h1).json()["items"]==[]
    assert c.get("/api/cart",headers=h2).json()["items"]==[]

def test_allergen_guard_and_confirmation_flow(tmp_path,monkeypatch):
    c=client_for(tmp_path,monkeypatch)
    h=make_user(c,allergens=["peanut"])
    dishes=json.load(open(main.os.path.join(main.DATA,"dishes.json"),encoding="utf8"))
    unsafe=next(d for d in dishes if "peanut" in d["allergens"])
    rejected=c.post("/api/cart/items",headers=h,json={"dish_id":unsafe["id"],"quantity":1})
    assert rejected.status_code==400
    restaurants=c.get("/api/restaurants",headers=h).json()
    menu=c.get(f'/api/restaurants/{restaurants[0]["id"]}/menu',headers=h).json()
    dish=menu["dishes"][0]
    assert c.post("/api/cart/items",headers=h,json={"dish_id":dish["id"],"quantity":1}).status_code==200
    preview=c.post("/api/orders/preview",headers=h).json()
    assert preview["requires_user_confirmation"] is True
    assert c.post("/api/orders",headers=h,json={"confirmation_id":"invalid"}).status_code==400
    order=c.post("/api/orders",headers=h,json={"confirmation_id":preview["confirmation_id"]})
    assert order.status_code==200

def test_order_lifecycle_advances_one_state_per_tick(tmp_path,monkeypatch):
    c=client_for(tmp_path,monkeypatch)
    h=make_user(c)
    restaurant=c.get("/api/restaurants",headers=h).json()[0]
    dish=c.get(f'/api/restaurants/{restaurant["id"]}/menu',headers=h).json()["dishes"][0]
    c.post("/api/cart/items",headers=h,json={"dish_id":dish["id"],"quantity":1})
    preview=c.post("/api/orders/preview",headers=h).json()
    order=c.post("/api/orders",headers=h,json={"confirmation_id":preview["confirmation_id"]}).json()
    states=[]
    for _ in range(5):
        states.append(c.get(f'/api/orders/{order["order_id"]}',headers=h).json()["status"])
        c.post("/api/simulator/tick")
    assert states==["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]


def test_over_2000_requires_extra_approval_before_preview(tmp_path,monkeypatch):
    c=client_for(tmp_path,monkeypatch)
    h=make_user(c)
    dishes=json.load(open(main.os.path.join(main.DATA,"dishes.json"),encoding="utf8"))
    d=next(x for x in dishes if x["veg_type"]=="veg" and x["price"]*10>2000)
    added=c.post("/api/cart/items",headers=h,json={"dish_id":d["id"],"quantity":10})
    assert added.status_code==200
    blocked=c.post("/api/orders/preview",headers=h,json={"approve_over_2000":False})
    assert blocked.status_code==200 and blocked.json()["requires_extra_approval"] is True
    approved=c.post("/api/orders/preview",headers=h,json={"approve_over_2000":True})
    assert approved.status_code==200 and approved.json()["confirmation_id"]
    placed=c.post("/api/orders",headers=h,json={"confirmation_id":approved.json()["confirmation_id"]})
    assert placed.status_code==200
