//! Make the measured targets of a source track available to template hosts.
use super::{Cell, Glyph, Line, Reading, Unit};
use crate::{
    cues::source::Binding,
    ruby_layout::source::{EventLayout, PlacedCell, Style},
};
use serde_json::{json, Map, Value};

fn cells(prefix: &str, glyphs: &[PlacedCell], style: &Style) -> Vec<Cell> {
    glyphs
        .iter()
        .map(|c| Cell {
            id: format!("{prefix}/text:{}:{}", c.start, c.end),
            start: c.start,
            end: c.end,
            x: c.position[0],
            scale: [style.scale_x / 100., style.scale_y / 100.],
            bounds: c.bounds,
            ink: c.ink.filter(|b| b[2] != 0.).map(|b| [b[0], b[0] + b[2]]),
            style: None,
            visible: !c.text.chars().all(crate::ass::whitespace),
        })
        .collect()
}
fn glyph(facts: &Glyph, role: &str, c: &PlacedCell, s: &Style, timing: &[[f64; 2]]) -> Value {
    json!({"id":facts.id,"role":role,"slot":c.slot,"timing":timing,"center":facts.center,
        "lineX":facts.line_x,"cellLeft":facts.cell_left,"fontSize":s.size,"emSize":c.em,"baseline":c.baseline_pivot[1],
        "cellRight":(c.bounds[0]+c.bounds[2]-c.position[0])/(s.scale_x/100.)})
}

pub(crate) fn catalog(
    id: &str,
    layout: &EventLayout,
    styles: [&Style; 2],
    vertical: bool,
    cues: &Binding,
) -> Result<Value, String> {
    let [body, ruby] = styles;
    let units: Vec<_> = layout
        .projection
        .units
        .iter()
        .map(|(a, b, segments)| Unit {
            range: [*a, *b],
            timing: segments.iter().map(|(s, _)| [s.3, s.4]).collect(),
        })
        .collect();
    let line = Line {
        id: id.to_owned(),
        length: layout.projection.size,
        bounds: layout.body.bounds,
        timing: units
            .iter()
            .flat_map(|u| u.timing.iter().copied())
            .collect(),
        body: cells(id, &layout.body.cells, body),
        readings: layout
            .readings
            .iter()
            .map(|row| Reading {
                unit: row.unit,
                segment: row.segment,
                host: units[row.unit].range[0],
                cells: cells(
                    &format!("{id}/ruby:{}:{}", row.unit, row.segment),
                    &row.row.cells,
                    ruby,
                ),
            })
            .collect(),
        units,
        vertical,
        cue_edge: None,
    };
    let plan = line.plan()?;
    let mut parents = Map::new();
    let mut targets = vec![
        json!({"id":id,"role":"line","center":plan.center,"emSize":layout.em,"timing":plan.timing.as_slice()}),
    ];
    for group in plan.groups {
        let spans = &line.units[group.index].timing;
        parents.insert(group.id.clone(), json!(id));
        targets.push(json!({"id":group.id,"role":"syllable","timing":group.timing.as_slice(),"center":[0.,0.],"position":group.pivot}));
        for (name, span) in group.segments.iter().zip(spans) {
            targets.push(json!({"id":name,"nodeId":group.id,"role":"segment","timing":[span],"center":[0.,0.]}));
        }
        let mut shared = [f64::INFINITY, f64::NEG_INFINITY];
        for bounds in group
            .body
            .iter()
            .map(|g| layout.body.cells[g.index].bounds)
            .chain(
                group
                    .readings
                    .iter()
                    .map(|r| layout.readings[r.index].row.bounds),
            )
        {
            shared = [
                shared[0].min(bounds[0]),
                shared[1].max(bounds[0] + bounds[2]),
            ];
        }
        let host = group.body.first().map(|g| layout.body.cells[g.index].slot);
        for c in group.body {
            let cell = &layout.body.cells[c.index];
            parents.insert(c.id.to_owned(), json!(group.id));
            let mut target = glyph(&c, "character", cell, body, spans);
            target["bodyDelta"] = json!(plan.center[0] - (cell.bounds[0] + cell.bounds[2] / 2.));
            target["unit"] = json!(group.index);
            target["host"] = json!(cell.slot);
            target["visible"] = json!(line.body[c.index].visible);
            targets.push(target);
        }
        for reading in group.readings {
            for c in reading.glyphs {
                let cell = &layout.readings[reading.index].row.cells[c.index];
                let mut target = glyph(
                    &c,
                    "ruby",
                    cell,
                    ruby,
                    &spans[reading.segment..=reading.segment],
                );
                target["host"] = json!(host);
                target["unit"] = json!(group.index);
                target["readingEdges"] =
                    json!(shared.map(|x| (x - cell.position[0]) / (ruby.scale_x / 100.)));
                target["visualTiming"] = json!(cell.timing.as_slice());
                parents.insert(c.id.to_owned(), json!(group.id));
                targets.push(target);
            }
        }
    }
    let mut icons = Vec::new();
    for cue in cues
        .cues
        .iter()
        .filter(|c| c.inline)
        .chain(cues.cues.iter().filter(|c| !c.inline))
    {
        let name = format!("{id}/cue:{}", cue.id);
        if cue.inline {
            parents.insert(name.clone(), json!(id));
        }
        targets.push(json!({"id":name,"role":"cue","timing":[],"position":cue.position,"lifetime":cue.lifetime}));
        for (i, p) in cue
            .parts
            .iter()
            .filter(|p| p.clip.is_some() && !p.after)
            .enumerate()
        {
            let icon = format!("{name}/icon:{i}");
            let [x, y, w, h] = p.rect;
            parents.insert(icon.clone(), json!(name));
            icons.push(json!({"id":icon,"role":"cue_icon","timing":[],"position":[x,y],"center":[w/2.,h/2.],"lifetime":p.lifetime}));
        }
    }
    targets.extend(icons);
    Ok(json!({"id":id,"targets":targets,"parents":parents}))
}
