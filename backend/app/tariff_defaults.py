"""Missing tariff templates, never set live prices or overwrite existing tariffs."""
from sqlalchemy import select
from app.models import Tariff
TEMPLATES=(('economy','Эконом'),('comfort','Комфорт'),('comfort_plus','Комфорт+'),('child','Детский'),('business','Бизнес'),('premier','Премьер'),('elite','Элит'),('ultima_xl','Ultima XL'),('minivan','Минивэн'))
ALIASES={'economy':{'econom','эконом'},'comfort_plus':{'comfort+','comfort-plus','комфорт+'},'child':{'kids','children','детский'},'premier':{'premium','премьер'},'minivan':{'mini_van','минивэн'}}
def template_missing(existing,code,name):
    keys={code,name.casefold(),*ALIASES.get(code,set())}
    return not any(str(v).strip().casefold() in keys for row in existing for v in row)

def ensure_templates(db,city_id):
    existing=db.execute(select(Tariff.code,Tariff.name,Tariff.vehicle_class).where(Tariff.city_id==city_id)).all()
    for code,name in TEMPLATES:
        if template_missing(existing,code,name):
            db.add(Tariff(city_id=city_id,code=code,name=name,vehicle_class=code,is_active=False,vehicle_approval_required=True,base_price_kopecks=0,price_per_km_kopecks=0,price_per_minute_kopecks=0,child_seat_surcharge_kopecks=0,animal_transport_surcharge_kopecks=0))
