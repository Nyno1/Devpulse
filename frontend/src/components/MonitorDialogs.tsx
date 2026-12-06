import { useState, type FormEvent, type InputHTMLAttributes, type KeyboardEvent } from "react";
import {
  emptyValues,
  MONITOR_LIMITS,
  toMonitorPayload,
  validateMonitorForm,
  type MonitorFormErrors,
  type MonitorFormValues,
  type MonitorPayload,
} from "../lib/monitorForm";
import "./MonitorDialogs.css";

interface MonitorFormDialogProps {
  mode: "create" | "edit";
  initial?: MonitorFormValues;
  pending: boolean;
  serverError: string | null;
  onCancel: () => void;
  onSubmit: (payload: MonitorPayload) => void;
}

export function MonitorFormDialog({
  mode,
  initial,
  pending,
  serverError,
  onCancel,
  onSubmit,
}: MonitorFormDialogProps) {
  const [values, setValues] = useState<MonitorFormValues>(() => initial ?? emptyValues());
  const [errors, setErrors] = useState<MonitorFormErrors>({});
  const titleId = `monitor-form-title-${mode}`;

  function setField(key: keyof MonitorFormValues, value: string) {
    setValues((prev) => ({ ...prev, [key]: value }));
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = validateMonitorForm(values);
    setErrors(found);
    if (Object.keys(found).length === 0) {
      onSubmit(toMonitorPayload(values));
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && !pending) {
      onCancel();
    }
  }

  function renderInput(
    key: keyof MonitorFormValues,
    label: string,
    props: InputHTMLAttributes<HTMLInputElement>,
  ) {
    const id = `monitor-field-${key}`;
    const error = errors[key];
    return (
      <div className="dialog__field">
        <label htmlFor={id}>{label}</label>
        <input
          id={id}
          value={values[key]}
          disabled={pending}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(event) => setField(key, event.target.value)}
          {...props}
        />
        {error && (
          <span id={`${id}-error`} className="dialog__error-text">
            {error}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="dialog-overlay">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="dialog"
        onKeyDown={handleKeyDown}
      >
        <h2 id={titleId}>{mode === "create" ? "Tambah monitor" : "Edit monitor"}</h2>
        <form className="dialog__form" onSubmit={handleSubmit} noValidate>
          {renderInput("name", "Nama", {
            type: "text",
            maxLength: MONITOR_LIMITS.nameMaxLength,
            autoComplete: "off",
          })}
          {renderInput("url", "URL", {
            type: "url",
            inputMode: "url",
            placeholder: "https://",
            autoComplete: "off",
          })}
          <div className="dialog__row">
            {renderInput("intervalSeconds", "Interval (detik)", { inputMode: "numeric" })}
            {renderInput("timeoutSeconds", "Timeout (detik)", { inputMode: "numeric" })}
            {renderInput("expectedStatusCode", "Status diharapkan", { inputMode: "numeric" })}
          </div>

          {serverError && (
            <p role="alert" className="dialog__error">
              {serverError}
            </p>
          )}

          <div className="dialog__actions">
            <button type="button" className="btn btn--secondary" onClick={onCancel} disabled={pending}>
              Batal
            </button>
            <button type="submit" className="btn btn--primary" disabled={pending}>
              {pending ? "Menyimpan..." : "Simpan"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

interface ConfirmDialogProps {
  title: string;
  message: string;
  confirmLabel: string;
  pending: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export function ConfirmDialog({
  title,
  message,
  confirmLabel,
  pending,
  error,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape" && !pending) {
      onCancel();
    }
  }

  return (
    <div className="dialog-overlay">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        aria-describedby="confirm-dialog-message"
        className="dialog"
        onKeyDown={handleKeyDown}
      >
        <h2 id="confirm-dialog-title">{title}</h2>
        <p id="confirm-dialog-message" className="dialog__message">
          {message}
        </p>
        {error && (
          <p role="alert" className="dialog__error">
            {error}
          </p>
        )}
        <div className="dialog__actions">
          <button type="button" className="btn btn--secondary" onClick={onCancel} disabled={pending}>
            Batal
          </button>
          <button type="button" className="btn btn--danger" onClick={onConfirm} disabled={pending}>
            {pending ? "Memproses..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
