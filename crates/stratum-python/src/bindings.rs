use super::{guarded, Failure, Handle};
use pyo3::{create_exception, exceptions::PyException, prelude::*};
use std::sync::Arc;

create_exception!(_native, NativeError, PyException);

impl From<Failure> for PyErr {
    fn from(e: Failure) -> Self {
        NativeError::new_err(e.code())
    }
}

#[pyclass(module = "stratum_native._native")]
struct Snapshot {
    inner: Option<Arc<Handle>>,
}

#[pyfunction]
fn load_snapshot(py: Python<'_>, batch: String, manifest: String) -> PyResult<Snapshot> {
    let handle = py.detach(move || guarded(|| Handle::load(&batch, &manifest)))?;
    Ok(Snapshot {
        inner: Some(Arc::new(handle)),
    })
}

#[pyfunction]
fn run_afce(
    py: Python<'_>,
    handle: &Bound<'_, Snapshot>,
    request: String,
    config: String,
) -> PyResult<String> {
    let pinned = handle.borrow().inner.clone().ok_or(Failure::Closed)?;
    Ok(py.detach(move || guarded(|| pinned.run(&request, &config).map(|v| v.to_string())))?)
}

#[pyfunction]
fn run_prism(
    py: Python<'_>,
    handle: &Bound<'_, Snapshot>,
    baseline: String,
    request: String,
) -> PyResult<String> {
    let pinned = handle.borrow().inner.clone().ok_or(Failure::Closed)?;
    Ok(py.detach(move || guarded(|| pinned.prism(&baseline, &request).map(|v| v.to_string())))?)
}

#[pyfunction]
fn generate_simulation(py: Python<'_>, schedule: String) -> PyResult<String> {
    Ok(py.detach(move || super::simulate(&schedule).map(|v| v.to_string()))?)
}

#[pyfunction]
fn close_snapshot(mut handle: PyRefMut<'_, Snapshot>) {
    handle.inner.take();
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("NativeError", m.py().get_type::<NativeError>())?;
    m.add_class::<Snapshot>()?;
    m.add_function(wrap_pyfunction!(load_snapshot, m)?)?;
    m.add_function(wrap_pyfunction!(run_afce, m)?)?;
    m.add_function(wrap_pyfunction!(run_prism, m)?)?;
    m.add_function(wrap_pyfunction!(generate_simulation, m)?)?;
    m.add_function(wrap_pyfunction!(close_snapshot, m)?)?;
    Ok(())
}
