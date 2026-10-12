"""
config/db_router.py
===================
Database router providing strict physical isolation between CRI (default database: spectral_lab.db)
and CRIN (crin database: crin_lab.db).
"""

class CRINDatabaseRouter:
    """
    A router to control all database operations on models in the
    CRIN application, isolating them to 'crin_lab.db'.
    """
    CRIN_APPS = {'crin'}

    def db_for_read(self, model, **hints):
        if model._meta.app_label in self.CRIN_APPS:
            return 'crin'
        return 'default'

    def db_for_write(self, model, **hints):
        if model._meta.app_label in self.CRIN_APPS:
            return 'crin'
        return 'default'

    def allow_relation(self, obj1, obj2, **hints):
        # Disallow cross-database foreign relations
        db_set = {'default', 'crin'}
        if obj1._state.db in db_set and obj2._state.db in db_set:
            return obj1._state.db == obj2._state.db
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label in self.CRIN_APPS:
            return db == 'crin'
        return db == 'default'
