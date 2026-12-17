"""Keep the browser and Qt connector geometry consistent."""

import json
import shutil
import subprocess
import unittest

from commonUtils.testing.stages import TestStage
from commonUtils.ui.card_graph.geometry import PORTS, arrowhead, port
from commonUtils.ui.card_graph.web import canvas_script


TEST_STAGE = TestStage.REGRESSION


class CardGeometryTests(unittest.TestCase):
    def test_ports_and_arrowheads_in_card_coordinates(self):
        rect = (20, 10, 120, 50)
        self.assertEqual([port(rect, side) for side in PORTS], [(80, 10), (140, 35), (80, 60), (20, 35)])
        self.assertEqual(arrowhead((0, 5), (10, 5), 8, 4), ((10, 5), (2, 9), (2, 1)))
        self.assertEqual(arrowhead((1, 1), (1, 1), 8, 4), ((1, 1), (-7, 5), (-7, -3)))

    @unittest.skipUnless(shutil.which('node'), 'Canvas JavaScript geometry requires Node.js')
    def test_canvas_ports_self_links_hits_and_arrowheads(self):
        probe = '''
            const rect = {x: 20, y: 10, width: 120, height: 50};
            const peer = {x: 200, y: 10, width: 60, height: 50};
            const route = CardGraph.route(rect, peer);
            const loop = CardGraph.route(rect, rect, {fromSide: 'right', toSide: 'right'});
            console.log(JSON.stringify({
                ports: CardGraph.sides.map(side => CardGraph.port(rect, side)),
                arrow: CardGraph.arrowhead({x: 30, y: 20}, {x: 3, y: 16}, 8, 4),
                nearest: CardGraph.nearestPort(rect, {x: 141, y: 37}, 3),
                hits: [CardGraph.hitRoute(route, {x: 165, y: 35}, 3),
                       CardGraph.hitRoute(route, {x: 165, y: 40}, 3)],
                route, loop
            }));
        '''
        result = subprocess.run(['node'], input=canvas_script() + '\n' + probe, text=True,
                                capture_output=True, check=True, timeout=15)
        actual = json.loads(result.stdout)
        self.assertEqual([(p['x'], p['y']) for p in actual['ports']], [port((20, 10, 120, 50), s) for s in PORTS])
        for point, expected in zip(actual['arrow'], arrowhead((30, 20), (3, 16), 8, 4)):
            self.assertAlmostEqual(point['x'], expected[0])
            self.assertAlmostEqual(point['y'], expected[1])
        self.assertEqual(actual['nearest']['side'], 'right')
        self.assertEqual(actual['route'], [{'x': 140, 'y': 35}, {'x': 200, 'y': 35}])
        self.assertEqual(actual['hits'], [True, False])
        self.assertNotEqual(actual['loop'][0], actual['loop'][-1])
        self.assertTrue(all(p['x'] > 140 for p in actual['loop'][1:-1]))
