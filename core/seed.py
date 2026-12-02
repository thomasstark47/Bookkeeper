"""Creates database tables and seeds default categories on startup."""
from sqlalchemy import func, select

import core.models  # noqa: F401  (registers models on Base.metadata)
from core.db import Base, SessionLocal, engine
from core.models import Category

DEFAULT_CATEGORIES: list[dict[str, str]] = [
    {
        "name": "Food",
        "emoji": "🍜",
        "type": "expense",
        "keywords": "food,noodle,rice,coffee,tea,lunch,dinner,breakfast,snack,meal",
    },
    {
        "name": "Transport",
        "emoji": "🚗",
        "type": "expense",
        "keywords": "taxi,grab,bus,bts,mrt,train,fuel,gas,petrol,parking,toll,motorbike",
    },
    {
        "name": "Shopping",
        "emoji": "🛍",
        "type": "expense",
        "keywords": "shopping,clothes,shoes,shirt,lazada,shopee,7-eleven,supermarket",
    },
    {
        "name": "Bills",
        "emoji": "🧾",
        "type": "expense",
        "keywords": "bill,rent,electricity,water,internet,phone,wifi,insurance",
    },
    {
        "name": "Health",
        "emoji": "💊",
        "type": "expense",
        "keywords": "health,doctor,hospital,clinic,medicine,pharmacy,dentist,gym",
    },
    {
        "name": "Entertainment",
        "emoji": "🎬",
        "type": "expense",
        "keywords": "movie,cinema,netflix,spotify,game,concert,party,bar,beer",
    },
    {
        "name": "Other",
        "emoji": "📦",
        "type": "expense",
        "keywords": "other,misc",
    },
    {
        "name": "Income",
        "emoji": "💰",
        "type": "income",
        "keywords": "salary,income,bonus,refund,interest,dividend,freelance",
    },
]


def init_db() -> None:
    """Create all tables and seed default categories when the categories table is empty."""
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        if session.scalar(select(func.count()).select_from(Category)):
            return
        session.add_all(
            Category(sort_order=index, **data)
            for index, data in enumerate(DEFAULT_CATEGORIES, start=1)
        )
        session.commit()
