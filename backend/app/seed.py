from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .core.database import Base, SessionLocal, engine
from .core.security import hash_password
from .models import LogisticsEvent, Order, Product, User


def initialize_database() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            return
        _seed(db)


def _seed(db: Session) -> None:
    users = [
        User(username="user_001", display_name="林晓", password_hash=hash_password("demo123"), role="CUSTOMER"),
        User(username="user_002", display_name="周然", password_hash=hash_password("demo123"), role="CUSTOMER"),
        User(username="admin_001", display_name="演示管理员", password_hash=hash_password("admin123"), role="ADMIN"),
    ]
    db.add_all(users)
    db.flush()

    products = [
        Product(
            sku="AUDIO-BUDS-X1",
            name="星澜 X1 蓝牙耳机",
            category="数码音频",
            price_cents=39900,
            stock=86,
            description="支持主动降噪和双设备连接的入耳式蓝牙耳机。",
            attributes={"蓝牙版本": "5.4", "续航": "单次 8 小时，搭配充电盒 32 小时", "防水": "IPX4"},
        ),
        Product(
            sku="KEY-MECH-K87",
            name="青轴 K87 机械键盘",
            category="电脑外设",
            price_cents=28900,
            stock=42,
            description="87 键紧凑布局，支持有线与蓝牙双模连接。",
            attributes={"轴体": "青轴", "连接": "USB-C / 蓝牙", "背光": "白色"},
        ),
        Product(
            sku="DISPLAY-P27",
            name="视界 P27 显示器",
            category="电脑外设",
            price_cents=129900,
            stock=18,
            description="27 英寸 2K IPS 显示器，适合办公和内容创作。",
            attributes={"分辨率": "2560x1440", "刷新率": "100Hz", "接口": "HDMI / DP / USB-C"},
        ),
        Product(
            sku="MOUSE-M3",
            name="轻羽 M3 无线鼠标",
            category="电脑外设",
            price_cents=15900,
            stock=120,
            description="轻量化双模无线鼠标。",
            attributes={"重量": "68g", "连接": "2.4G / 蓝牙", "DPI": "800-12000"},
        ),
    ]
    db.add_all(products)
    db.flush()

    user_a, user_b = users[0], users[1]
    orders = [
        Order(order_no="ORD-10001", user_id=user_a.id, product_id=products[0].id, quantity=1, amount_cents=39900, status="IN_TRANSIT", created_at=_dt(2026, 7, 26, 9, 30)),
        Order(order_no="ORD-10002", user_id=user_a.id, product_id=products[1].id, quantity=1, amount_cents=28900, status="DELIVERED", created_at=_dt(2026, 7, 18, 12, 10)),
        Order(order_no="ORD-10003", user_id=user_a.id, product_id=products[2].id, quantity=1, amount_cents=129900, status="PENDING_PAYMENT", created_at=_dt(2026, 7, 28, 20, 40)),
        Order(order_no="ORD-10004", user_id=user_a.id, product_id=products[3].id, quantity=1, amount_cents=15900, status="REFUNDED", created_at=_dt(2026, 6, 30, 8, 15)),
        Order(order_no="ORD-20001", user_id=user_b.id, product_id=products[0].id, quantity=1, amount_cents=39900, status="SHIPPED", created_at=_dt(2026, 7, 27, 14, 20)),
    ]
    db.add_all(orders)
    db.flush()

    db.add_all(
        [
            LogisticsEvent(order_id=orders[0].id, status="SHIPPED", description="商品已从杭州仓库发出", occurred_at=_dt(2026, 7, 26, 10, 30)),
            LogisticsEvent(order_id=orders[0].id, status="IN_TRANSIT", description="到达上海分拨中心", occurred_at=_dt(2026, 7, 27, 15, 20)),
            LogisticsEvent(order_id=orders[0].id, status="IN_TRANSIT", description="正在运往北京分拨中心", occurred_at=_dt(2026, 7, 28, 9, 10)),
            LogisticsEvent(order_id=orders[1].id, status="DELIVERED", description="已由本人签收", occurred_at=_dt(2026, 7, 21, 16, 45)),
            LogisticsEvent(order_id=orders[4].id, status="SHIPPED", description="商品已揽收", occurred_at=_dt(2026, 7, 28, 11, 5)),
        ]
    )
    db.commit()


def _dt(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)

