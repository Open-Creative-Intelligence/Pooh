"""VGGT-Omega in overlapping 100-frame batches, joined on the shared frames (reconstruction/geometry.py)."""
import unittest
import numpy as np
from spatial_harness.reconstruction.geometry import merge_windows, similarity, unproject


def rot(axis, a):
    c, s = np.cos(a), np.sin(a); x, y, z = axis / np.linalg.norm(axis)
    return np.array([[c+x*x*(1-c), x*y*(1-c)-z*s, x*z*(1-c)+y*s], [y*x*(1-c)+z*s, c+y*y*(1-c), y*z*(1-c)-x*s], [z*x*(1-c)-y*s, z*y*(1-c)+x*s, c+z*z*(1-c)]])


class Batches(unittest.TestCase):
    def scene(self, n=30, h=12, w=16):
        """A camera walking along +x past a wall, seen as the true world."""
        k = np.array([[20., 0, w/2], [0, 20., h/2], [0, 0, 1]])
        ext, depth = [], []
        for i in range(n):
            e = np.zeros((3, 4)); e[:3, :3] = rot(np.array([0, 1., 0]), .01*i); e[:, 3] = -e[:3, :3] @ np.array([.1*i, 0, 0]); ext.append(e)
            depth.append(4 + .3*np.sin(np.arange(h)[:, None]/3) + .2*np.cos(np.arange(w)[None]/4) + .01*i)
        return np.array(depth), np.array(ext), np.repeat(k[None], n, 0)

    def batch(self, depth, ext, k, idx, s, R, t):
        """What a batch predicts: the true scene in its own similarity frame X_b = (R^T (X - t)) / s."""
        e = []
        for i in idx:
            rc = ext[i][:3, :3] @ R; e.append(np.concatenate([rc, ((ext[i][:3, 3] + ext[i][:3, :3] @ t) / s)[:, None]], 1))
        d = depth[idx] / s
        rgb = np.zeros((*d.shape, 3), 'uint8'); conf = np.ones_like(d)
        return rgb, d, conf, np.array(e), k[idx]

    def test_similarity_recovers_a_known_transform_with_outliers(self):
        rng = np.random.default_rng(1); a = rng.normal(size=(500, 3)); R = rot(np.array([1., 2, 3]), .7)
        b = 2.5 * a @ R.T + np.array([1., -2, .5]); b[:40] += 5
        s, R2, t, res = similarity(a, b)
        self.assertAlmostEqual(s, 2.5, 6); np.testing.assert_allclose(R2, R, atol=1e-6); self.assertLess(res, 1e-6)

    def test_two_batches_join_into_the_first_ones_world(self):
        depth, ext, k = self.scene()
        w = [list(range(0, 20)), list(range(15, 30))]
        first = self.batch(depth, ext, k, w[0], 1.0, np.eye(3), np.zeros(3))
        second = self.batch(depth, ext, k, w[1], 1.7, rot(np.array([.3, 1, .2]), .9), np.array([2., -1, 3]))
        rgb, d, conf, e, kk, report = merge_windows([first, second], w)
        self.assertEqual(len(d), 30); self.assertEqual(report[1]['overlap'], 5)
        self.assertAlmostEqual(report[1]['scale'], 1.7, 5); self.assertLess(report[1]['median_residual_relative'], 1e-6)
        for i in (0, 19, 20, 29):   # every frame, first batch or joined, lands where the truth is
            np.testing.assert_allclose(unproject(d[i], kk[i], e[i]), unproject(depth[i], k[i], ext[i]), atol=1e-6)

    def test_handover_spreads_a_disagreement_over_the_shared_frames(self):
        depth, ext, k = self.scene()
        w = [list(range(0, 20)), list(range(15, 30))]
        first = self.batch(depth, ext, k, w[0], 1.0, np.eye(3), np.zeros(3))
        second = list(self.batch(depth, ext, k, w[1], 1.0, np.eye(3), np.zeros(3)))
        second[3] = second[3].copy(); second[3][:, :, 3] += second[3][:, :, :3] @ np.array([0, .2, 0])   # the later batch sees the track 0.2 lower
        _, d, _, e, _, _ = merge_windows([first, tuple(second)], w)
        c = np.array([-x[:3, :3].T @ x[:3, 3] for x in e]); steps = np.linalg.norm(np.diff(c, axis=0), axis=1)
        self.assertLess(steps.max(), .1 + .2 / 5)   # never the whole 0.2 at once

    def test_photos_in_every_batch_anchor_the_join_and_land_in_the_first_world(self):
        depth, ext, k = self.scene(n=34)
        # frames 0-29 are video; 30-33 stand for photos and are put in both batches
        w = [list(range(0, 18)) + [30, 31, 32, 33], list(range(14, 30)) + [30, 31, 32, 33]]
        first = self.batch(depth, ext, k, w[0], 1.0, np.eye(3), np.zeros(3))
        second = self.batch(depth, ext, k, w[1], .6, rot(np.array([1., .2, 0]), -.5), np.array([0., 4, 1]))
        _, d, _, e, kk, report = merge_windows([first, second], w, anchors=[30, 31, 32, 33])
        self.assertEqual(len(d), 34); self.assertEqual(report[1]['overlap'], 8)
        for i in (0, 20, 29, 31):
            np.testing.assert_allclose(unproject(d[i], kk[i], e[i]), unproject(depth[i], k[i], ext[i]), atol=1e-6)

    def test_batches_must_overlap(self):
        depth, ext, k = self.scene()
        a = self.batch(depth, ext, k, list(range(0, 10)), 1, np.eye(3), np.zeros(3)); b = self.batch(depth, ext, k, list(range(10, 20)), 1, np.eye(3), np.zeros(3))
        with self.assertRaises(ValueError): merge_windows([a, b], [list(range(0, 10)), list(range(10, 20))])


if __name__ == '__main__':
    unittest.main()
