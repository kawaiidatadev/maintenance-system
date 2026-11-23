"""Folios consecutivos seguros con varias PCs escribiendo a la vez.

Dos instancias pueden calcular el mismo "siguiente número" al mismo tiempo; la restricción UNIQUE
de la base rechaza al segundo. ``insert_with_folio`` reintenta con el siguiente folio libre.
Debe llamarse cuando el objeto es lo primero pendiente en la transacción (antes de agregar hijos).
"""
import random
import time

from sqlalchemy.exc import IntegrityError

from app import db


class FolioError(RuntimeError):
    pass


def insert_with_folio(obj, attr, generator, attempts=12, commit=False):
    """Asigna ``attr`` con ``generator()`` e inserta ``obj``; reintenta si el folio ya fue tomado."""
    last_error = None
    for attempt in range(attempts):
        setattr(obj, attr, generator())
        db.session.add(obj)
        try:
            if commit:
                db.session.commit()
            else:
                db.session.flush()
            return obj
        except IntegrityError as exc:
            db.session.rollback()
            message = str(getattr(exc, 'orig', exc)).lower()
            if 'unique' not in message and 'duplicate' not in message:
                raise
            last_error = exc
            time.sleep(random.uniform(0.05, 0.25) * (attempt + 1))
    raise FolioError(f'No se pudo asignar un folio único tras {attempts} intentos') from last_error
