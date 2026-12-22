//! Offline JSON adapter for the same FSRS-6 parameter training routine Anki uses.
//! No collection paths, user text or persisted state enter this process.
use fsrs::{
    CombinedProgressState, ComputeParametersInput, DEFAULT_PARAMETERS, FSRS, FSRSItem, FSRSReview,
    TrainingConfig, compute_parameters, filter_outlier,
};
use serde::{Deserialize, Serialize};
use std::io::{self, Read};

const ENGINE: &str = "fsrs-rs-6.6.2";

#[derive(Deserialize)]
struct Request {
    items: Vec<Vec<(u32, u32)>>,
    card_ids: Option<Vec<i64>>,
    parameters: Option<Vec<f32>>,
}

#[derive(Debug, Serialize)]
struct Response {
    engine: &'static str,
    status: &'static str,
    samples: usize,
    parameters: Option<Vec<f32>>,
    default_loss: Option<f32>,
    before_loss: Option<f32>,
    after_loss: Option<f32>,
}

fn outcome(status: &'static str, samples: usize) -> Response {
    Response { engine: ENGINE, status, samples, parameters: None,
        default_loss: None, before_loss: None, after_loss: None }
}

fn fit(request: Request) -> Result<Response, &'static str> {
    // Match Anki's params.rs. The 256-review limit is the crate's default.
    let config = TrainingConfig { num_epochs: 8, ..Default::default() };
    let current = request.parameters.as_deref().unwrap_or(&DEFAULT_PARAMETERS);
    if current.len() != 21 || current.iter().any(|x| !x.is_finite()) {
        return Err("invalid current parameters");
    }
    let ids: Vec<_> = request.card_ids.unwrap_or_else(|| (0..request.items.len() as i64).collect());
    if ids.len() != request.items.len() {
        return Err("card_ids must align with items");
    }
    let mut items = Vec::with_capacity(ids.len());
    for row in request.items {
        if !(2..=config.max_seq_len).contains(&row.len()) || row[0].1 != 0
            || row.last().unwrap().1 == 0 || row.iter().any(|(r,_)| !(1..=4).contains(r)) {
            return Err("invalid FSRS review sequence");
        }
        items.push(FSRSItem {
            reviews: row.into_iter().map(|(rating,delta_t)| FSRSReview { rating, delta_t }).collect()
        });
    }
    // This debug override changes the crate's notion of a training sample.
    if std::env::var_os("FSRS_NO_OUTLIER").is_some() {
        return Err("FSRS_NO_OUTLIER must be unset");
    }
    // Use the pinned crate's outlier filter only to report actual counts and
    // distinguish initialization-only data. Always train on the original inputs:
    // compute_parameters performs the same filtering internally, retaining IDs.
    let init = items.iter().filter(|x| x.long_term_review_cnt() == 1).cloned().collect();
    let (initial_count, samples) = {
        let (initial, training) = filter_outlier(init, items.clone());
        (initial.len(), training.len())
    };
    if samples < 8 || initial_count == 0 {
        return Ok(outcome("insufficient", samples));
    }
    if samples < 64 || samples == initial_count {
        return Ok(outcome("initial_only", samples));
    }
    let progress = CombinedProgressState::new_shared();
    let parameters = compute_parameters(ComputeParametersInput {
        train_set: items.clone(),
        card_ids: Some(ids.clone()),
        progress: Some(progress.clone()),
        enable_short_term: true,
        num_relearning_steps: Some(1),
        training_config: Some(config),
    }).map_err(|_| "FSRS optimization failed")?;
    // A short-circuit from the library (including initialization-only results)
    // never starts any training epochs. Do not mistake that for a trained model.
    let state = progress.lock().map_err(|_| "no training state")?;
    if !state.finished() || state.total() != config.num_epochs * samples
        || parameters.len() != 21 || parameters.iter().any(|x| !x.is_finite()) {
        return Err("incomplete optimization");
    }
    let evaluate = |weights: &[f32]| {
        let score = FSRS::new(weights)
            .and_then(|m| m.evaluate_with_card_ids(items.clone(), ids.clone(), |_| true))
            .map_err(|_| "FSRS evaluation failed")?.log_loss;
        if !score.is_finite() { return Err("non-finite loss"); }
        Ok(score)
    };
    let default = evaluate(&DEFAULT_PARAMETERS)?;
    let before = if current == DEFAULT_PARAMETERS { default } else { evaluate(current)? };
    let after = evaluate(&parameters)?;
    let improved = after < before.min(default);
    Ok(Response {
        status: if improved { "optimized" } else { "no_gain" },
        parameters: improved.then_some(parameters),
        before_loss: Some(before),
        default_loss: Some(default),
        after_loss: Some(after),
        ..outcome("no_gain", samples)
    })
}

fn read_fit() -> Result<Response, &'static str> {
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data).map_err(|_| "input read failed")?;
    let request = serde_json::from_slice(&data).map_err(|_| "invalid JSON input")?;
    drop(data);
    fit(request)
}

fn main() {
    let response = match read_fit() {
        Ok(response) => response,
        Err(reason) => {
            eprintln!("{reason}");
            outcome("error", 0)
        }
    };
    println!("{}", serde_json::to_string(&response).unwrap());
    if response.status == "error" {
        std::process::exit(2);
    }
}
