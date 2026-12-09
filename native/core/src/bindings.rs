//! Fit transition durations to the allocated lyric display window.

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
}

impl FitWindow {
    pub(crate) fn fit(
        &self,
        anchor: Anchor,
        duration: f64,
        offset: f64,
        fit_end: Option<&str>,
    ) -> Option<Fitted> {
        let scale = match anchor {
            Anchor::Display("enter") => self.scales[0],
            Anchor::Display(_) => self.scales[1],
            _ => 1.,
        };
        let mut duration = duration * scale;
        if let Anchor::Time(at) = anchor {
            match fit_end.filter(|_| self.adaptive) {
                Some("before_exit") => {
                    duration = duration.min(self.timing.max(self.release) - at - offset);
                }
                Some("display") => duration = duration.min(self.display - at - offset),
                _ => (),
            }
        }
        (duration > 0.).then_some(Fitted {
            anchor,
            duration,
            offset: offset * scale,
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
