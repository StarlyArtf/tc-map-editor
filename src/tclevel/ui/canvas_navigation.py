"""Viewport-sized navigation room, independent of document/model bounds."""
from PySide6.QtCore import QPoint,QPointF,QRectF


def _scene_delta(view, pixels):
    inverse,valid=view.transform().inverted()
    if not valid:return QPointF()
    return inverse.map(QPointF(pixels))-inverse.map(QPointF())


def _viewport_center(view):
    return QPointF(view.viewport().width()/2,view.viewport().height()/2)


def ensure_pan_space(view, bounds=None, zoom_factor=1.0):
    """Grow near an edge while keeping the scene point at viewport (0, 0)."""
    if view.scene() is None or getattr(view,'_adjusting_pan_space',False):return
    visible=view.mapToScene(view.viewport().rect()).boundingRect()
    if visible.isEmpty():return
    origin=view.mapToScene(QPoint())
    required=visible.united(bounds) if bounds is not None else visible
    width,height=visible.width()/zoom_factor,visible.height()/zoom_factor
    required=required.adjusted(-width,-height,width,height)
    current=view.sceneRect()
    if current.contains(required):return
    view._adjusting_pan_space=True
    try:
        view.setSceneRect(current.united(required))
        # Scrollbars appearing can resize the viewport. Preserve its origin,
        # rather than letting the camera jump to a new viewport center.
        view.centerOn(origin+_scene_delta(view,_viewport_center(view)))
    finally:view._adjusting_pan_space=False


def pan_canvas(view, pixels):
    origin=view.mapToScene(QPoint());movement=_scene_delta(view,pixels)
    target=view.mapToScene(view.viewport().rect()).boundingRect().translated(-movement)
    ensure_pan_space(view,target)
    view.centerOn(origin+_scene_delta(view,_viewport_center(view))-movement)


def center_canvas(view, point):
    visible=view.mapToScene(view.viewport().rect()).boundingRect()
    target=QRectF(point.x()-visible.width()/2,point.y()-visible.height()/2,visible.width(),visible.height())
    ensure_pan_space(view,target)
    view.centerOn(point)
