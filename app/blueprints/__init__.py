"""Paquete de blueprints.

No importa nada a propósito: antes re-exportaba todos los blueprints y cualquier
import de app.blueprints.<x>.models cargaba la aplicación completa, provocando
importaciones circulares. create_app() importa cada blueprint explícitamente.
"""
