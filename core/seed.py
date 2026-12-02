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
        "keywords": "food,noodle,rice,coffee,tea,lunch,dinner,breakfast,snack,meal,"
        "အစားအစာ,ထမင်း,ခေါက်ဆွဲ,ကော်ဖီ,လက်ဖက်ရည်,မုန့်,နံနက်စာ,နေ့လယ်စာ,ညစာ",
    },
    {
        "name": "Transport",
        "emoji": "🚗",
        "type": "expense",
        "keywords": "taxi,grab,bus,bts,mrt,train,fuel,gas,petrol,parking,toll,motorbike,"
        "တက္ကစီ,ဘတ်စ်ကား,ရထား,ဓာတ်ဆီ,ကားပါကင်,ကားခ,ဆိုင်ကယ်",
    },
    {
        "name": "Shopping",
        "emoji": "🛍",
        "type": "expense",
        "keywords": "shopping,clothes,shoes,shirt,lazada,shopee,7-eleven,supermarket,"
        "ဈေးဝယ်,အဝတ်အစား,ဖိနပ်,အင်္ကျီ,ဈေး,စူပါမားကတ်",
    },
    {
        "name": "Bills",
        "emoji": "🧾",
        "type": "expense",
        "keywords": "bill,rent,electricity,water,internet,phone,wifi,insurance,"
        "အိမ်လခ,မီးဖိုး,ရေဖိုး,အင်တာနက်,ဖုန်းဘေလ်,ဘေလ်,အာမခံ",
    },
    {
        "name": "Health",
        "emoji": "💊",
        "type": "expense",
        "keywords": "health,doctor,hospital,clinic,medicine,pharmacy,dentist,gym,"
        "ဆရာဝန်,ဆေးရုံ,ဆေးခန်း,ဆေး,ဆေးဆိုင်,သွားဆရာဝန်",
    },
    {
        "name": "Entertainment",
        "emoji": "🎬",
        "type": "expense",
        "keywords": "movie,cinema,netflix,spotify,game,concert,party,bar,beer,"
        "ရုပ်ရှင်,ဂိမ်း,ဖျော်ဖြေပွဲ,ပါတီ,ဘီယာ,အပျော်ခရီး",
    },
    {
        "name": "Other",
        "emoji": "📦",
        "type": "expense",
        "keywords": "other,misc,အခြား,အထွေထွေ",
    },
    {
        "name": "Income",
        "emoji": "💰",
        "type": "income",
        "keywords": "salary,income,bonus,refund,interest,dividend,freelance,"
        "လစာ,ဝင်ငွေ,ဘောနပ်စ်,ငွေပြန်အမ်း,အတိုး,အမြတ်ဝေစု",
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
