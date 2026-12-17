# Card graphs

Use `commonUtils.ui.card_graph` to render cards and connections with a
host-owned model. The host supplies card identity, geometry, content, selection
and the rules for creating links.

## Canvas 2D

Insert `commonUtils.ui.card_graph.web.canvas_script()` before the host scripts.
`CardGraph.fillCard` and `strokeCard` paint a rounded card by default. Supply a
`trace(context, rect)` callback for other shapes. A rectangle has `x`, `y`,
`width` and `height` fields in the host's canvas coordinates.

`port` locates a side midpoint. Use `nearestPort` for a connection handle,
`route` for a connection with optional explicit sides or a self-loop, and
`hitRoute` to select a painted route. `drawConnection` accepts a sequence of
points, optional dash lengths, and arrowheads at either end. A host may draw
its own routes using the same points and arrowhead geometry.

## Qt

`commonUtils.ui.card_graph.qt.CardButton` is a checkable button that accepts a
content layout and signals hover, focus and keyboard tracing. Call
`set_chrome` with the host's colors and optional corner radius. Its label,
status controls and nested actions remain host-owned.

Use `geometry.port` with an `(x, y, width, height)` tuple to locate card ports.
`qt.arrow_polygon` and `qt.paint_connection` paint a routed `QPainterPath`
with optional arrowheads and junctions. Routing can account for host-specific
gates, lanes and obstacles. The painter retains its incoming state.
