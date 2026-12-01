//! Fit lyric rule durations to row handoffs and bind paint aliases to node-local clocks.
pub(crate) mod line;

#[derive(Clone, Copy, serde::Serialize)]
#[serde(untagged)]
pub(crate) enum Anchor {
    Display(&'static str),
    Time(f64),
}
pub(crate) struct FitWindow {
    pub scales: [f64; 2],
    pub display: f64,
    pub release: f64,
    pub timing: f64,
    pub adaptive: bool,
}
pub(crate) struct Fitted {
    anchor: Anchor,
    duration: f64,
    offset: f64,
    #[allow(dead_code)]
    pub(crate) prefix: f64,
    #[allow(dead_code)]
    pub(crate) hold: bool,
}

impl FitWindow {
    pub(crate) fn fit(
        &self,
        anchor: Anchor,
        duration: f64,
        offset: f64,
        cue: bool,
        fit_end: Option<&str>,
        mut hold: bool,
    ) -> Option<Fitted> {
        let scale = match (anchor, cue) {
            (Anchor::Display("enter"), false) => self.scales[0],
            (Anchor::Display(_), false) => self.scales[1],
            _ => 1.,
        };
        let mut duration = duration * scale;
        let mut prefix = 1.;
        if let Anchor::Time(at) = anchor {
            match fit_end.filter(|_| self.adaptive) {
                Some("before_exit") => {
                    let room = self.timing.max(self.release) - at - offset;
                    if room < duration {
                        prefix = if duration > 0. {
                            room.max(0.) / duration
                        } else {
                            0.
                        };
                        duration = room;
                        hold = false;
                    }
                }
                Some("display") => duration = duration.min(self.display - at - offset),
                _ => (),
            }
        }
        (duration > 0.).then_some(Fitted {
            anchor,
            duration,
            offset: offset * scale,
            prefix,
            hold,
        })
    }
}
impl Fitted {
    pub(crate) fn absolute(&self, [birth, end]: [f64; 2]) -> [f64; 2] {
        let at = match self.anchor {
            Anchor::Display("enter") => birth,
            Anchor::Display(_) => end - self.duration,
            Anchor::Time(t) => t,
        };
        [at + self.offset, self.duration]
    }
}
