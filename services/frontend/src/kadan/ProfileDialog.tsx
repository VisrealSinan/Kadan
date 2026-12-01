import { useEffect, useRef, useState } from "react";
import { Palette } from "lucide-react";
import PetAvatar from "./PetAvatar";
import { saveProfileRetrying } from "./agentSettings";
import { busyLabel } from "./confirmLabels";
import ProblemMessage from "./ProblemMessage";
import { usePetRefSheet } from "./PetContext";
import { retryable } from "./problem";
import { USER_SEED, type UserProfile } from "./profile";

interface Props {
  profile: UserProfile;
  onSaved: (profile: UserProfile) => void;
  /** Opens the pet editor in place of this dialog. */
  onEditPet: () => void;
  onClose: () => void;
}

/** The person's own name and pet, shown on their Group Chat messages. */
export default function ProfileDialog({ profile, onSaved, onEditPet, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const active = useRef(true);
  const sheet = usePetRefSheet(profile.pet);
  const [name, setName] = useState(profile.display_name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>("");

  useEffect(() => {
    active.current = true;
    dialog.current?.showModal();
    return () => { active.current = false; };
  }, []);

  function close() {
    if (busy) return;
    onClose();
  }

  // **Try again** saves what is typed now.
  const latest = useRef({ profile, name });
  useEffect(() => { latest.current = { profile, name }; });

  async function save(event?: React.FormEvent) {
    event?.preventDefault();
    const current = event ? { profile, name } : latest.current;
    const trimmed = current.name.trim();
    if (busy || !trimmed) return;
    if (trimmed === current.profile.display_name) { onClose(); return; }
    setBusy(true);
    setError("");
    try {
      const saved = await saveProfileRetrying(current.profile, { display_name: trimmed });
      if (!active.current) return;
      onSaved(saved);
      onClose();
    } catch (e) {
      if (active.current) setError(retryable(e, () => void save()));
    } finally {
      if (active.current) setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} className="profile-dialog" aria-labelledby="profile-title"
      onCancel={(event) => { event.preventDefault(); close(); }}>
      <form onSubmit={save}>
        <h2 id="profile-title">Your profile</h2>
        <div className="profile-pet">
          <PetAvatar sheet={sheet} seed={USER_SEED} size={88} state="waving" />
          <button type="button" disabled={busy} onClick={onEditPet}>
            <Palette size={15} />
            Change pet
          </button>
        </div>
        <label>
          Your name
          <input autoFocus required maxLength={200} value={name} disabled={busy}
            onChange={(event) => setName(event.target.value)} />
        </label>
        <p className="field-hint">Your name and pet appear on your Group Chat messages.</p>
        <ProblemMessage error={error} retrying={busy} />
        <div className="form-actions">
          <button type="button" disabled={busy} onClick={close}>Cancel</button>
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? busyLabel("Save") : "Save"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
