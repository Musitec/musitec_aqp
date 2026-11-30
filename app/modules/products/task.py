from app.db.mongo import products_collection
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
import random

DISCOUNTS = [10, 15, 20]
PERU_TZ = ZoneInfo("America/Lima")
UTC = timezone.utc
CHRISTMAS_CATALOG = "Kits robóticos"
CHRISTMAS_LABEL = "Oferta navideña"

def christmas_period(now: datetime):
    now_local=now.astimezone(PERU_TZ)
    year=now_local.year
    november_15=datetime(year, 11, 15, tzinfo=PERU_TZ)
    days_until_monday = (7 - november_15.weekday()) % 7
    start_local=november_15+timedelta(days=days_until_monday)
    end_local=datetime(year+1, 1, 1, 0, 0, 0, tzinfo=PERU_TZ)
    return(start_local.astimezone(UTC), end_local.astimezone(UTC))

def is_christmas_seasson(now: datetime)->bool:
    now_local=now.astimezone(PERU_TZ)
    start_discount, stop_discount = christmas_period(now)
    now_utc = now_local.astimezone(UTC)
    return start_discount <= now_utc < stop_discount

async def apply_christmas_discounts(now: datetime):
    await products_collection.update_many(
        {
            "discount": {"$gt": 0},
            "catalog": {"$ne": CHRISTMAS_CATALOG},
            "is_active": True,
            "is_blocked": False
        },
        {
            "$set": {
                "discount": 0,
                "startDiscount": None,
                "stopDiscount": None
            }
        }
    )
    result = await products_collection.update_many(
        {
            "catalog": CHRISTMAS_CATALOG,
            "is_active": True,
            "is_blocked": False
        },
        {
            "$set": {
                "discount": 0,
                "startDiscount": None,
                "stopDiscount": None,
                "promotionLabel": CHRISTMAS_LABEL
            }
        }
    )
    start_discount, stop_discount = christmas_period(now)
    return {
        "applied": result.modified_count,
        "promotionLabel": CHRISTMAS_LABEL,
        "startDiscount": start_discount.isoformat(),
        "stopDiscount": stop_discount.isoformat()
    }

async def remove_christmas_promotion():
    result = await products_collection.update_many(
        {
            "promotionLabel": CHRISTMAS_LABEL
        },
        {
            "$unset": {
                "promotionLabel": ""
            }
        }
    )
    return {
        "removed": result.modified_count
    }

def monday_midnight_of_week(now: datetime) -> datetime:
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    now_local = now.astimezone(PERU_TZ)
    monday = now_local - timedelta(days=now_local.weekday())
    monday_local_midnight = datetime.combine(
        monday.date(),
        time(0, 0),
        tzinfo=PERU_TZ
    )
    return monday_local_midnight.astimezone(timezone.utc)

def next_monday_midnight(now: datetime) -> datetime:
    return monday_midnight_of_week(now) + timedelta(days=7)

async def count_current_weekly_discounts(now: datetime) -> int:
    start_week = monday_midnight_of_week(now)
    end_week = next_monday_midnight(now)
    return await products_collection.count_documents({
        "startDiscount": {"$gte": start_week, "$lt": end_week},
        "discount": {"$gt": 0}
    })

async def select_products_for_weekly_discount(limit: int):
    cursor = products_collection.find({
        "is_active": True,
        "is_blocked": False,
        "stock": {"$gt": 0},
        "discount": 0
    })
    products = [p async for p in cursor]
    random.shuffle(products)
    return products[:limit]

async def apply_weekly_discounts():
    now_utc = datetime.now(UTC)
    if is_christmas_seasson(now_utc):
        return await apply_christmas_discounts(now_utc)
    await remove_christmas_promotion()
    start_week = monday_midnight_of_week(now_utc)
    end_week = next_monday_midnight(now_utc)
    current_count = await count_current_weekly_discounts(now_utc)
    if current_count >= 3:
        return {
            "applied": 0,
            "message": "Los descuentos semanales ya están completos"
        }
    missing = 3 - current_count
    products = await select_products_for_weekly_discount(missing)
    if not products:
        return {
            "applied": 0,
            "message": "No hay productos disponibles para descuento"
        }
    for product in products:
        await products_collection.update_one(
            {"_id": product["_id"]},
            {
                "$set": {
                    "discount": random.choice(DISCOUNTS),
                    "startDiscount": start_week,
                    "stopDiscount": end_week
                }
            }
        )
    return {
        "applied": len(products),
        "startDiscount": start_week.isoformat(),
        "stopDiscount": end_week.isoformat()
    }