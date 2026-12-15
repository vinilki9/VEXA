import unittest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from alembic.migration import MigrationContext
from alembic.operations import Operations
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
from app.database import Base
from app import models, organization_models, organization_access_models
from app.models import User, City, Branch, DispatcherProfile, Tariff, TariffPricePermission, TariffChangeHistory
from app.organization_access_models import AuditLog
from app.tariff_permissions import PricingActor, set_grant, require_price, can_price
from app.tariff_defaults import ensure_templates
from app.schemas import TariffUpdate, TariffCreate
from app.main import update_tariff, create_tariff, pricing_tariffs
from app.dynamic_pricing_api import update_dynamic_pricing_settings, DynamicPricingUpdate

class PricingPermissionsTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');Base.metadata.create_all(self.engine);self.db=Session(self.engine)
  self.admin=User(username='admin');self.chief=User(username='chief');self.staff=User(username='staff');self.c1=City(code='spb',name='Санкт-Петербург');self.c2=City(code='krasnodar',name='Краснодар')
  self.db.add_all([self.admin,self.chief,self.staff,self.c1,self.c2]);self.db.flush();self.b=Branch(city_id=self.c1.id,name='one');self.db.add(self.b);self.db.flush();self.db.add_all([DispatcherProfile(user_id=self.chief.id,role='chief_dispatcher'),DispatcherProfile(user_id=self.staff.id,role='dispatcher',branch_id=self.b.id)]);self.db.commit()
  self.a=PricingActor(self.admin,True);self.ch=PricingActor(self.chief);self.st=PricingActor(self.staff)
  for c in [self.c1,self.c2]:ensure_templates(self.db,c.id)
  self.db.commit();self.tariff=self.db.scalar(select(Tariff).where(Tariff.city_id==self.c1.id,Tariff.code=='economy'))
 def tearDown(self):self.db.close();self.engine.dispose()
 def grant(self,actor,city,granted=True):
  set_grant(self.db,self.admin.id,actor.id,city.id,granted,'Проверка разрешения');self.db.commit()
 def deny(self,call,status=403):
  with self.assertRaises(HTTPException) as ctx:call()
  self.assertEqual(ctx.exception.status_code,status);self.db.rollback()
 def test_no_default_even_chief(self):
  for actor in (self.ch,self.st):self.deny(lambda:require_price(self.db,actor,self.c1.id))
  self.assertTrue(can_price(self.db,self.a,self.c1.id))
 def test_city_scope_and_revoke(self):
  self.grant(self.ch,self.c1);self.assertTrue(can_price(self.db,self.ch,self.c1.id));self.deny(lambda:require_price(self.db,self.ch,self.c2.id));self.grant(self.ch,self.c1,False);self.deny(lambda:require_price(self.db,self.ch,self.c1.id));self.assertEqual(len(self.db.scalars(select(AuditLog).where(AuditLog.action=='permission.tariff_prices')).all()),2)
 def test_branch_scope(self):
  self.deny(lambda:self.grant(self.st,self.c2),422);self.grant(self.st,self.c1);self.assertTrue(can_price(self.db,self.st,self.c1.id));self.b.is_active=False;self.db.commit();self.assertFalse(can_price(self.db,self.st,self.c1.id))
 def test_update_denied_and_granted(self):
  self.deny(lambda:update_tariff(self.tariff.id,TariffUpdate(base_price_kopecks=5000),self.ch,self.db));self.grant(self.ch,self.c1);out=update_tariff(self.tariff.id,TariffUpdate(base_price_kopecks=5000),self.ch,self.db);self.assertEqual(out['base_price_kopecks'],5000);self.assertFalse(out['is_active']);self.assertEqual(self.db.scalar(select(TariffChangeHistory)).changed_by_user_id,self.ch.id);self.grant(self.ch,self.c1,False);self.deny(lambda:update_tariff(self.tariff.id,TariffUpdate(base_price_kopecks=6000),self.ch,self.db))
 def test_delegate_cannot_activate_rename_create(self):
  self.grant(self.ch,self.c1)
  self.deny(lambda:update_tariff(self.tariff.id,TariffUpdate(is_active=True),self.ch,self.db));self.deny(lambda:update_tariff(self.tariff.id,TariffUpdate(name='Other'),self.ch,self.db));self.deny(lambda:create_tariff(TariffCreate(city_code=self.c1.code,code='extra',name='Extra',vehicle_class='extra',base_price_kopecks=100,price_per_km_kopecks=0,price_per_minute_kopecks=0),self.ch,self.db))
 def test_admin_can_price_and_activate(self):
  self.deny(lambda:update_tariff(self.tariff.id,TariffUpdate(is_active=True),self.a,self.db),422)
  out=update_tariff(self.tariff.id,TariffUpdate(base_price_kopecks=5000,is_active=True),self.a,self.db);self.assertTrue(out['is_active']);self.assertTrue(self.tariff.vehicle_approval_required)
 def test_inactive_templates_no_overwrite(self):
  rows=self.db.scalars(select(Tariff).where(Tariff.city_id==self.c1.id)).all();self.assertEqual(len(rows),9);self.assertTrue(all(not t.is_active and t.vehicle_approval_required for t in rows));self.tariff.base_price_kopecks=5000;self.db.commit();ensure_templates(self.db,self.c1.id);self.db.commit();self.assertEqual(len(self.db.scalars(select(Tariff).where(Tariff.city_id==self.c1.id)).all()),9);self.assertEqual(self.tariff.base_price_kopecks,5000)
 def test_dynamic_price_permission(self):
  self.deny(lambda:update_dynamic_pricing_settings(DynamicPricingUpdate(max_multiplier='2.0'),self.c1.id,None,self.ch,self.db));self.grant(self.ch,self.c1);update_dynamic_pricing_settings(DynamicPricingUpdate(max_multiplier='2.0'),self.c1.id,None,self.ch,self.db);self.grant(self.ch,self.c1,False);self.deny(lambda:update_dynamic_pricing_settings(DynamicPricingUpdate(max_multiplier='2.1'),self.c1.id,None,self.ch,self.db))
 def test_pricing_list_flags(self):
  self.assertFalse(pricing_tariffs(self.c1.id,self.ch,self.db)['can_edit']);self.grant(self.ch,self.c1);self.assertTrue(pricing_tariffs(self.c1.id,self.ch,self.db)['can_edit']);self.assertFalse(pricing_tariffs(self.c2.id,self.ch,self.db)['can_edit']);self.deny(lambda:pricing_tariffs(self.c2.id,self.st,self.db))
 def test_migration_seeds_missing_preserves_existing(self):
  city=City(code='migration',name='Migration');self.db.add(city);self.db.flush();self.db.add(Tariff(city_id=city.id,code='economy',name='Эконом',vehicle_class='economy',base_price_kopecks=4321,is_active=True));self.db.commit();cid=city.id;self.db.close()
  path=Path(__file__).resolve().parents[1]/'migrations/versions/0037_tariff_permissions.py';spec=spec_from_file_location('mig37',path);m=module_from_spec(spec);spec.loader.exec_module(m)
  with self.engine.begin() as conn:
   TariffPricePermission.__table__.drop(conn)
   with Operations.context(MigrationContext.configure(conn)):m.upgrade()
  self.db=Session(self.engine);rows=self.db.scalars(select(Tariff).where(Tariff.city_id==cid)).all();self.assertEqual(len(rows),9);existing=next(t for t in rows if t.code=='economy');self.assertEqual(existing.base_price_kopecks,4321);self.assertTrue(existing.is_active);self.assertTrue(all(not t.is_active for t in rows if t.code!='economy'))

if __name__=='__main__':unittest.main()
