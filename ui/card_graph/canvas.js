/* Canvas 2D card and connection primitives. Coordinates belong to the host. */
const CardGraph = (() => {
    'use strict';
    const {ports, radius} = /*CARD_OPTIONS*/null;
    const sides = Object.freeze(Object.keys(ports));

    function port(rect, side) {
        const [across, down] = sides.includes(side) ? ports[side] : [.5, .5];
        return {x: rect.x + rect.width * across, y: rect.y + rect.height * down};
    }

    function anchor(rect, other, side) {
        if (!side) {
            const dx = other.x + other.width / 2 - (rect.x + rect.width / 2);
            const dy = other.y + other.height / 2 - (rect.y + rect.height / 2);
            side = Math.abs(dx) / Math.max(rect.width, 1) >= Math.abs(dy) / Math.max(rect.height, 1) ?
                (dx >= 0 ? 'right' : 'left') : (dy >= 0 ? 'bottom' : 'top');
        }
        return port(rect, side);
    }

    function loop(rect, from = 'right', to = 'top') {
        const normals = [[0, -1], [1, 0], [0, 1], [-1, 0]];
        let i = sides.includes(from) ? sides.indexOf(from) : 1;
        const j = sides.includes(to) ? sides.indexOf(to) : 0;
        const a = port(rect, sides[i]), b = port(rect, sides[j]), pad = 28;
        const outside = (p, [x, y]) => ({x: p.x + pad * x, y: p.y + pad * y});
        const out = outside(a, normals[i]), enter = outside(b, normals[j]);
        if (i === j) {
            const axis = normals[i][0] ? 'y' : 'x';
            const delta = Math.min(8, (axis === 'x' ? rect.width : rect.height) / 4);
            a[axis] -= delta;
            out[axis] -= delta;
            b[axis] += delta;
            enter[axis] += delta;
            return [a, out, enter, b];
        }
        const left = rect.x - pad, right = rect.x + rect.width + pad;
        const top = rect.y - pad, bottom = rect.y + rect.height + pad;
        const corners = [{x: right, y: top}, {x: right, y: bottom}, {x: left, y: bottom}, {x: left, y: top}];
        const points = [a, out];
        const step = (j - i + 4) % 4 === 3 ? -1 : 1;
        while (i !== j) {
            points.push(corners[step === 1 ? i : (i + 3) % 4]);
            i = (i + step + 4) % 4;
        }
        return [...points, enter, b];
    }

    function route(from, to, {fromSide, toSide, self = from === to} = {}) {
        return self ? loop(from, fromSide, toSide) : [anchor(from, to, fromSide), anchor(to, from, toSide)];
    }

    function nearestPort(rect, point, tolerance) {
        let best = null;
        for (const side of sides) {
            const at = port(rect, side), distance = Math.hypot(point.x - at.x, point.y - at.y);
            if (distance < tolerance && (!best || distance < best.distance))
                best = {side, distance};
        }
        return best;
    }

    function segmentDistance(p, a, b) {
        const dx = b.x - a.x, dy = b.y - a.y, len = dx * dx + dy * dy;
        const t = len ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / len)) : 0;
        return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
    }

    function hitRoute(points, point, tolerance) {
        return points.some((end, index) => index > 0 && segmentDistance(point, points[index - 1], end) < tolerance);
    }

    function arrowhead(start, tip, length, halfWidth) {
        const dx = tip.x - start.x, dy = tip.y - start.y, d = Math.hypot(dx, dy);
        const ux = d ? dx / d : 1, uy = d ? dy / d : 0;
        const x = tip.x - length * ux, y = tip.y - length * uy;
        return [tip, {x: x - uy * halfWidth, y: y + ux * halfWidth},
                     {x: x + uy * halfWidth, y: y - ux * halfWidth}];
    }

    function tracePoints(ctx, points) {
        ctx.beginPath();
        ctx.moveTo(points[0].x, points[0].y);
        for (let index = 1; index < points.length; index++)
            ctx.lineTo(points[index].x, points[index].y);
    }

    function drawConnection(ctx, points, {color, width, dash = [], cap = 'butt',
                                          startArrow = false, endArrow = false, arrowSize = 9}) {
        if (points.length < 2)
            return;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        ctx.lineCap = cap;
        ctx.setLineDash(dash);
        tracePoints(ctx, points);
        ctx.stroke();
        const arrow = (from, tip) => {
            tracePoints(ctx, arrowhead(from, tip, arrowSize * Math.cos(.45), arrowSize * Math.sin(.45)));
            ctx.closePath();
            ctx.fill();
        };
        ctx.fillStyle = color;
        if (startArrow)
            arrow(points[1], points[0]);
        if (endArrow)
            arrow(points.at(-2), points.at(-1));
        ctx.restore();
    }

    function rounded(ctx, x, y, w, h, cornerRadius = radius) {
        if (ctx.roundRect)
            ctx.roundRect(x, y, w, h, Math.max(0, cornerRadius));
        else
            ctx.rect(x, y, w, h);
    }

    function traceCard(ctx, {x, y, width, height}) {
        ctx.beginPath();
        rounded(ctx, x, y, width, height);
    }

    function fillCard(ctx, rect, {fill, trace = traceCard, shadow = null}) {
        ctx.save();
        if (shadow) {
            ctx.shadowColor = shadow.color;
            ctx.shadowBlur = shadow.blur;
            ctx.shadowOffsetY = shadow.offsetY;
        }
        ctx.fillStyle = fill;
        trace(ctx, rect);
        ctx.fill();
        ctx.restore();
    }

    function strokeCard(ctx, rect, {color, width, trace = traceCard}) {
        ctx.strokeStyle = color;
        ctx.lineWidth = width;
        trace(ctx, rect);
        ctx.stroke();
    }

    return Object.freeze({radius, sides, port, route, nearestPort, segmentDistance, hitRoute, arrowhead,
                          drawConnection, rounded, fillCard, strokeCard});
})();
