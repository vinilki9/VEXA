"""Explicit price permissions and inactive missing tariff templates."""
from alembic import op
import sqlalchemy as sa
import uuid
from datetime import datetime, timezone
revision='0037_tariff_permissions'
down_revision='0036_vehicle_catalog_region'
branch_labels=None
depends_on=None
TEMPLATES=(('economy','Эконом'),('comfort','Комфорт'),('comfort_plus','Комфорт+'),('child','Детский'),('business','Бизнес'),('premier','Премьер'),('elite','Элит'),('ultima_xl','Ultima XL'),('minivan','Минивэн'))
ALIASES={'economy':{'econom','эконом'},'comfort_plus':{'comfort+','comfort-plus','комфорт+'},'child':{'kids','children','детский'},'premier':{'premium','премьер'},'minivan':{'mini_van','минивэн'}}
def upgrade():
    op.create_table('tariff_price_permissions',sa.Column('user_id',sa.Uuid(),sa.ForeignKey('users.id',ondelete='CASCADE'),primary_key=True),sa.Column('city_id',sa.Uuid(),sa.ForeignKey('cities.id',ondelete='CASCADE'),primary_key=True),sa.Column('granted',sa.Boolean(),nullable=False),sa.Column('updated_by',sa.Uuid(),sa.ForeignKey('users.id'),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    db=op.get_bind();meta=sa.MetaData();cities=sa.Table('cities',meta,autoload_with=db);tariffs=sa.Table('tariffs',meta,autoload_with=db)
    for city_id in db.execute(sa.select(cities.c.id)).scalars():
        rows=db.execute(sa.select(tariffs.c.code,tariffs.c.name,tariffs.c.vehicle_class).where(tariffs.c.city_id==city_id)).all()
        for code,name in TEMPLATES:
            keys={code,name.casefold(),*ALIASES.get(code,set())}
            if any(str(v).strip().casefold() in keys for row in rows for v in row):continue
            db.execute(tariffs.insert().values(id=(uuid.uuid4().hex if db.dialect.name=="sqlite" else uuid.uuid4()),city_id=city_id,code=code,name=name,vehicle_class=code,is_active=False,vehicle_approval_required=True,base_price_kopecks=0,price_per_km_kopecks=0,price_per_minute_kopecks=0,included_km=0,included_minutes=0,free_wait_minutes=0,waiting_price_per_minute_kopecks=0,stop_price_kopecks=0,child_seat_surcharge_kopecks=0,animal_transport_surcharge_kopecks=0,cargo_vehicle_surcharges={},cargo_loader_price_per_person_kopecks=0,created_at=datetime.now(timezone.utc)))
def downgrade():
    # Preserve tariff data; deleting potentially used tariffs would lose business records.
    op.drop_table('tariff_price_permissions')
