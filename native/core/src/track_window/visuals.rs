//! Occupancy of authored children before a row receives its final display window.
use super::{lifetime, union, Span};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Visual {
    parent: Option<usize>,
    lifetime: Option<Span>,
    clock_start: Option<f64>,
    #[serde(default)]
    group: bool,
    #[serde(default)]
    animations: Vec<Span>,
}

pub(super) fn required(visuals: &[Visual], row: Span) -> Result<Option<Span>, &'static str> {
    let mut windows: Vec<Option<Span>> = Vec::with_capacity(visuals.len());
    let mut required: Option<Span> = None;
    let mut reserve = |s| required = Some(required.map_or(s, |old| union(old, s)));
    for v in visuals {
        let parent = match v.parent {
            Some(i) if i < windows.len() && visuals[i].group => windows[i],
            Some(_) => return Err("visual parent must be an earlier group"),
            None => None,
        };
        let window = match v.lifetime {
            Some(span) if span != row => {
                let [start, end] = lifetime(span)?;
                Some(parent.map_or(span, |[a, b]| [a.max(start), b.min(end)]))
            }
            _ => parent,
        };
        windows.push(window);
        if let Some(span) = window.filter(|s| !v.group && s[0] < s[1]) {
            reserve(span);
        }
        let origin = v.clock_start.unwrap_or(v.lifetime.unwrap_or(row)[0]);
        for &[a, b] in &v.animations {
            let span = [origin + a, origin + b];
            if b < a || !span.iter().all(|t| t.is_finite()) {
                return Err("invalid visual animation interval");
            }
            reserve(span);
        }
    }
    Ok(required)
}
