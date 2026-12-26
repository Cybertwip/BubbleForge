//! Bubble Forge SIM. The desktop and CLI share a time-domain energy ledger.
pub mod field;
pub mod recovery;
pub mod sim;
#[cfg(feature = "desktop")]
pub mod ui;
pub mod wiring;
