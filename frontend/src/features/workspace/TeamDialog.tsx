import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { addCompanyMember, listCompanyMembers } from "../../api/auth";
import type { CompanyMember, MembershipRole } from "../../api/auth";

interface TeamDialogProps {
  companyId: string;
  companyName: string;
  currentRole: MembershipRole;
  onClose: () => void;
}

export default function TeamDialog({
  companyId,
  companyName,
  currentRole,
  onClose,
}: TeamDialogProps) {
  const [members, setMembers] = useState<CompanyMember[]>([]);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<MembershipRole>("reviewer");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    listCompanyMembers(companyId)
      .then((loaded) => {
        if (active) setMembers(loaded);
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : "Could not load team members.");
        }
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [companyId]);

  async function handleAddMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSaving(true);
    setError("");
    try {
      const added = await addCompanyMember(companyId, {
        email: email.trim(),
        ...(fullName.trim() ? { full_name: fullName.trim() } : {}),
        role,
      });
      setMembers((current) => {
        const remaining = current.filter((item) => item.user_id !== added.user_id);
        return [...remaining, added];
      });
      setEmail("");
      setFullName("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not add team member.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation">
      <section
        className="dialog-card cw-team-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="team-dialog-title"
      >
        <div className="dialog-header">
          <div>
            <p className="eyebrow">{companyName}</p>
            <h2 id="team-dialog-title">Team &amp; reviewer roles</h2>
          </div>
          <button className="button button-secondary" type="button" onClick={onClose}>
            Close
          </button>
        </div>

        {error && (
          <div className="notice notice-error" role="alert">
            {error}
          </div>
        )}

        {isLoading ? (
          <p className="notice" role="status">Loading team members…</p>
        ) : (
          <ul className="cw-member-list">
            {members.map((member) => (
              <li key={member.user_id} className="cw-member-row">
                <div>
                  <strong>{member.full_name}</strong>
                  <span>{member.email}</span>
                </div>
                <span className="cw-pill cw-pill-neutral">{member.role}</span>
              </li>
            ))}
          </ul>
        )}

        {currentRole === "admin" && (
          <form className="cw-form cw-team-form" onSubmit={handleAddMember}>
            <h3>Add or update teammate</h3>
            <div className="cw-team-form-grid">
              <div className="cw-field">
                <label htmlFor="member-email">Work email</label>
                <input
                  id="member-email"
                  type="email"
                  required
                  placeholder="colleague@company.in"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                />
              </div>
              <div className="cw-field">
                <label htmlFor="member-name">Full name</label>
                <input
                  id="member-name"
                  type="text"
                  placeholder="Optional"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                />
              </div>
              <div className="cw-field">
                <label htmlFor="member-role">Role</label>
                <select
                  id="member-role"
                  value={role}
                  onChange={(event) => setRole(event.target.value as MembershipRole)}
                >
                  <option value="reviewer">Reviewer</option>
                  <option value="admin">Admin</option>
                  <option value="viewer">Viewer</option>
                </select>
              </div>
            </div>
            <div className="dialog-actions">
              <button
                className="button button-primary"
                type="submit"
                disabled={isSaving || !email.trim()}
              >
                {isSaving ? "Saving…" : "Save member"}
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}
