import { useState } from "react";
import api from "../services/api";
import { useAsync } from "../services/useAsync";
import { Empty, ErrorState, Loading } from "../components/StateViews";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * Contact customization: add, remove, enable or disable toxicity detection per sender.
 * Every change is saved with PUT /preferences (full list) and rolled back on error.
 */
export default function Customization() {
  const prefs = useAsync(() => api.getPreferences(), []);
  const [form, setForm] = useState({ sender_email: "", display_name: "", detection_enabled: false });
  const [formError, setFormError] = useState(null);
  const [saveError, setSaveError] = useState(null);
  const [saving, setSaving] = useState(false);

  async function save(next) {
    const previous = prefs.data;
    prefs.setData(next); // optimistic
    setSaving(true);
    setSaveError(null);
    try {
      const saved = await api.putPreferences(
        next.map(({ sender_email, display_name, detection_enabled }) => ({ sender_email, display_name, detection_enabled })),
      );
      prefs.setData(saved);
      return true;
    } catch (e) {
      prefs.setData(previous);
      setSaveError(e.message);
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function add(e) {
    e.preventDefault();
    const email = form.sender_email.trim().toLowerCase();
    if (!EMAIL_RE.test(email)) return setFormError("Enter a valid e-mail address.");
    if (prefs.data.some((p) => p.sender_email === email)) return setFormError("This contact is already in the list.");
    setFormError(null);
    const ok = await save([...prefs.data, { ...form, sender_email: email, id: `new-${email}` }]);
    if (ok) setForm({ sender_email: "", display_name: "", detection_enabled: false });
  }

  const toggle = (p) =>
    save(prefs.data.map((x) => (x.sender_email === p.sender_email ? { ...x, detection_enabled: !x.detection_enabled } : x)));
  const remove = (p) => save(prefs.data.filter((x) => x.sender_email !== p.sender_email));

  return (
    <div className="page narrow">
      <h1>Contacts</h1>
      <p className="muted">
        Turn detection <strong>off</strong> for people you trust: their mail is never analyzed and always allowed.
        Senders not listed here are always checked.
      </p>

      <section className="card">
        <h2>Add a contact</h2>
        <form className="stack" onSubmit={add} noValidate>
          <div className="row">
            <input
              aria-label="Contact e-mail"
              placeholder="friend@example.com"
              value={form.sender_email}
              onChange={(e) => setForm({ ...form, sender_email: e.target.value })}
            />
            <input
              aria-label="Name (optional)"
              placeholder="Name (optional)"
              value={form.display_name}
              onChange={(e) => setForm({ ...form, display_name: e.target.value })}
            />
          </div>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={form.detection_enabled}
              onChange={(e) => setForm({ ...form, detection_enabled: e.target.checked })}
            />
            Keep toxicity detection on for this contact
          </label>
          {formError && <div className="field-error" role="alert">{formError}</div>}
          <div>
            <button className="btn btn-primary" disabled={saving || !prefs.data}>Add contact</button>
          </div>
        </form>
      </section>

      {saveError && <div className="banner banner-error" role="alert">Could not save: {saveError}</div>}

      {prefs.loading && !prefs.data ? (
        <Loading />
      ) : prefs.error ? (
        <ErrorState error={prefs.error} onRetry={prefs.reload} />
      ) : prefs.data.length === 0 ? (
        <Empty title="No contacts customized">All senders are checked for toxicity.</Empty>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th>Contact</th>
              <th>Toxicity detection</th>
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {prefs.data.map((p) => (
              <tr key={p.sender_email}>
                <td>
                  <div>{p.display_name || p.sender_email}</div>
                  {p.display_name && <div className="muted small">{p.sender_email}</div>}
                </td>
                <td>
                  <label className="switch">
                    <input
                      type="checkbox"
                      role="switch"
                      aria-label={`Detection for ${p.sender_email}`}
                      checked={p.detection_enabled}
                      disabled={saving}
                      onChange={() => toggle(p)}
                    />
                    <span>{p.detection_enabled ? "On" : "Off (exempt)"}</span>
                  </label>
                </td>
                <td className="right">
                  <button className="btn btn-small btn-danger" disabled={saving} onClick={() => remove(p)}>
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
