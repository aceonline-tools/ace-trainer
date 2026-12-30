//! The drawing of a route seen from above: the shape as an SVG path in a box 1000 on its longer side, and where a
//! ship goes on it. Pure, so it is tested without a window. Screen x is the game's x, screen y is minus the game's z
//! (north is up). The height is not used.

/// The path is simplified to about this many points; a drawing needs no more.
pub const MAX_POINTS: usize = 120;
const BOX: f64 = 1000.0;
const PAD: f64 = 36.0;
/// The drawing is never flatter than 1 : 4, so it keeps a size a marker can sit in.
const MAX_ASPECT: f64 = 4.0;

#[derive(Clone, Debug, PartialEq)]
pub struct Drawing {
    pub commands: String,
    /// Width / height of the box.
    pub aspect: f32,
    /// Start and end, as fractions of the box.
    pub start: (f32, f32),
    pub end: (f32, f32),
    /// To place other positions on the same drawing.
    frame: Frame,
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Frame {
    min_x: f64,
    max_z: f64,
    /// The game's metres to box units.
    scale: f64,
    /// Where the data starts inside the padded box, in box units.
    off_x: f64,
    off_y: f64,
    w: f64,
    h: f64,
}

impl Frame {
    /// A game position as fractions of the box (they may lie outside 0..1).
    fn at(&self, pos: [f64; 3]) -> (f32, f32) {
        let x = self.off_x + (pos[0] - self.min_x) * self.scale;
        let y = self.off_y + (self.max_z - pos[2]) * self.scale;
        ((x / self.w) as f32, (y / self.h) as f32)
    }
}

impl Drawing {
    /// The ship at `pos` as fractions of the box, or None if it is far outside the drawing.
    pub fn ship(&self, pos: [f64; 3]) -> Option<(f32, f32)> {
        let (x, y) = self.frame.at(pos);
        (x > -0.08 && x < 1.08 && y > -0.08 && y < 1.08).then_some((x, y))
    }
}

/// Draws `points`. None if there is nothing to draw (no points, or a point that is not a number).
pub fn draw(points: &[[f64; 3]]) -> Option<Drawing> {
    if points.is_empty() || points.iter().any(|p| !(p[0].is_finite() && p[2].is_finite())) {
        return None;
    }
    let (mut min_x, mut max_x, mut min_z, mut max_z) = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
    for p in points {
        min_x = min_x.min(p[0]);
        max_x = max_x.max(p[0]);
        min_z = min_z.min(p[2]);
        max_z = max_z.max(p[2]);
    }
    let big = (max_x - min_x).max(max_z - min_z).max(1.0);
    let (ex, ez) = (
        (max_x - min_x).max(big / MAX_ASPECT),
        (max_z - min_z).max(big / MAX_ASPECT),
    );
    let scale = (BOX - 2.0 * PAD) / ex.max(ez);
    let (w, h) = (ex * scale + 2.0 * PAD, ez * scale + 2.0 * PAD);
    let frame = Frame {
        min_x,
        max_z,
        scale,
        // The data sits in the middle of the padded extent.
        off_x: PAD + (ex - (max_x - min_x)) * scale / 2.0,
        off_y: PAD + (ez - (max_z - min_z)) * scale / 2.0,
        w,
        h,
    };
    let screen: Vec<(f64, f64)> = points
        .iter()
        .map(|p| {
            let (x, y) = frame.at(*p);
            (f64::from(x) * w, f64::from(y) * h)
        })
        .collect();
    let kept = simplify(&screen, MAX_POINTS);
    let mut commands = String::new();
    for (n, i) in kept.iter().enumerate() {
        let (x, y) = screen[*i];
        commands.push_str(&format!("{} {x:.1} {y:.1} ", if n == 0 { "M" } else { "L" }));
    }
    if kept.len() == 1 {
        // One point: a dot, drawn as a zero-length line.
        let (x, y) = screen[0];
        commands.push_str(&format!("L {:.1} {y:.1}", x + 0.1));
    }
    let first = frame.at(points[0]);
    let last = frame.at(points[points.len() - 1]);
    Some(Drawing {
        commands,
        aspect: (w / h) as f32,
        start: first,
        end: last,
        frame,
    })
}

/// The indexes to keep: the ends, and the points that matter for the shape (Ramer-Douglas-Peucker). At most `max`.
pub fn simplify(points: &[(f64, f64)], max: usize) -> Vec<usize> {
    let n = points.len();
    if n <= 2 {
        return (0..n).collect();
    }
    let mut epsilon = 0.5;
    loop {
        let kept = rdp(points, epsilon);
        if kept.len() <= max {
            return kept;
        }
        epsilon *= 1.6;
    }
}

fn rdp(points: &[(f64, f64)], epsilon: f64) -> Vec<usize> {
    let n = points.len();
    let mut keep = vec![false; n];
    keep[0] = true;
    keep[n - 1] = true;
    let mut stack = vec![(0, n - 1)];
    while let Some((a, b)) = stack.pop() {
        let mut far = (0.0, 0);
        for i in a + 1..b {
            let d = distance(points[i], points[a], points[b]);
            if d > far.0 {
                far = (d, i);
            }
        }
        if far.0 > epsilon {
            keep[far.1] = true;
            stack.push((a, far.1));
            stack.push((far.1, b));
        }
    }
    (0..n).filter(|i| keep[*i]).collect()
}

/// How far `p` is from the segment a-b.
fn distance(p: (f64, f64), a: (f64, f64), b: (f64, f64)) -> f64 {
    let (dx, dy) = (b.0 - a.0, b.1 - a.1);
    let len2 = dx * dx + dy * dy;
    let t = if len2 == 0.0 {
        0.0
    } else {
        (((p.0 - a.0) * dx + (p.1 - a.1) * dy) / len2).clamp(0.0, 1.0)
    };
    ((p.0 - (a.0 + t * dx)).powi(2) + (p.1 - (a.1 + t * dy)).powi(2)).sqrt()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nothing_to_draw() {
        assert!(draw(&[]).is_none());
        assert!(draw(&[[f64::NAN, 0.0, 0.0]]).is_none());
    }

    #[test]
    fn aspect_follows_the_shape_and_is_never_extreme() {
        let wide = draw(&[[0.0, 0.0, 0.0], [4000.0, 0.0, 1000.0]]).unwrap();
        assert!(wide.aspect > 2.8 && wide.aspect <= 4.0, "{}", wide.aspect);
        let line = draw(&[[0.0, 0.0, 0.0], [5000.0, 0.0, 0.0]]).unwrap();
        assert!(line.aspect <= 4.6 && line.aspect > 3.0, "{}", line.aspect);
        let tall = draw(&[[0.0, 0.0, 0.0], [10.0, 0.0, 5000.0]]).unwrap();
        assert!(tall.aspect < 0.5 && tall.aspect > 0.2, "{}", tall.aspect);
        let dot = draw(&[[7.0, 1.0, 7.0]]).unwrap();
        assert!(dot.aspect > 0.9 && dot.aspect < 1.1);
    }

    #[test]
    fn north_is_up_and_the_ends_are_marked_where_the_route_starts_and_ends() {
        let d = draw(&[[0.0, 0.0, 0.0], [1000.0, 0.0, 1000.0]]).unwrap();
        // Start: left, bottom. End: right, top.
        assert!(d.start.0 < 0.2 && d.start.1 > 0.8, "{:?}", d.start);
        assert!(d.end.0 > 0.8 && d.end.1 < 0.2, "{:?}", d.end);
    }

    #[test]
    fn hundreds_of_points_are_simplified_and_the_ends_stay() {
        let points: Vec<[f64; 3]> = (0..800)
            .map(|i| {
                let a = f64::from(i) / 800.0 * 12.0;
                [a.cos() * 900.0 + f64::from(i) * 0.3, 0.0, a.sin() * 700.0]
            })
            .collect();
        let d = draw(&points).unwrap();
        let count = d.commands.matches(['M', 'L']).count();
        assert!(count <= MAX_POINTS && count > 20, "{count}");
        assert!(d.commands.starts_with('M'));
    }

    #[test]
    fn a_straight_line_needs_two_points() {
        let points: Vec<(f64, f64)> = (0..50).map(|i| (f64::from(i), f64::from(i) * 2.0)).collect();
        assert_eq!(simplify(&points, 120), vec![0, 49]);
    }

    #[test]
    fn the_ship_lands_on_the_route_and_is_dropped_when_far_away() {
        let d = draw(&[[0.0, 0.0, 0.0], [1000.0, 0.0, 1000.0]]).unwrap();
        let on_start = d.ship([0.0, 0.0, 0.0]).unwrap();
        assert!((on_start.0 - d.start.0).abs() < 1e-4 && (on_start.1 - d.start.1).abs() < 1e-4);
        assert!(d.ship([90_000.0, 0.0, 0.0]).is_none());
    }
}
