/**
 * Danger zone (bottom of Profile): "Delete my data" and "Delete my account".
 *
 * Both are synchronous on purpose (the one allowed exception to the background-job rule): the dialog stays open with
 * a spinner on its button until the server answers, because a delete the user cannot see finish is one they will
 * repeat. Data: needs a ticked checkbox; account: needs "DELETE" typed. The shared demo accounts (Ana, Ben) get
 * no buttons, only a line saying why, so nobody in the audience wipes the demo (the server refuses too).
 *
 * After "Delete my data": a toast, the per-user "seen" flags are cleared and the user lands on Profile's CV upload,
 * as a new account would. After "Delete my account": signed out, then the login page.
 */
import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import { AUTH_CONFIG_KEY } from "../../api/queries";
import { isSeededDemo, useAuth } from "../../auth";
import { Icon } from "../../components/Icon";
import { useToast } from "../../components/toast";
import { Button, Card, ErrorBox, SectionTitle, inputClass } from "../../components/ui";

const CONFIRM_WORD = "DELETE";
/** Per-user flags this browser keeps (onboarding, tour, skill picks): a fresh account has none of them. */
const userFlags = (userId: number) => [`autocv.onboardingSeen.${userId}`, `autocv.tourSeen.${userId}`, "autocv.skillPicks"];

export function DangerZone() {
  const { user } = useAuth();
  const [open, setOpen] = useState<"data" | "account" | null>(null);
  if (!user) return null;
  return (
    <Card className="border-bad/40" data-testid="danger-zone">
      <SectionTitle icon="alert" tile="bg-bad-bg text-bad">
        Danger zone
      </SectionTitle>
      {isSeededDemo(user) ? (
        <p className="text-sm text-ink-muted" data-testid="danger-demo-note">
          {user.display_name} is a shared demo account, so it can't be deleted. Sign in as a new user to try deleting.
        </p>
      ) : (
        <div className="flex flex-col gap-4">
          <Row
            title="Delete my data"
            text="Remove your CVs, facts, preferences, matches, applications and assistant history. You keep your login and start again from the CV upload."
            action={
              <Button variant="danger" onClick={() => setOpen("data")} data-testid="delete-data-open">
                <Icon name="trash" size={16} />
                Delete my data
              </Button>
            }
          />
          <Row
            title="Delete my account"
            text="Remove all of the above and the account itself. You are signed out and can't sign in again."
            action={
              <Button variant="danger" onClick={() => setOpen("account")} data-testid="delete-account-open">
                <Icon name="trash" size={16} />
                Delete my account
              </Button>
            }
          />
        </div>
      )}
      <DeleteDataDialog open={open === "data"} onClose={() => setOpen(null)} />
      <DeleteAccountDialog open={open === "account"} onClose={() => setOpen(null)} />
    </Card>
  );
}

function Row({ title, text, action }: { title: string; text: string; action: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
      <div className="min-w-0">
        <p className="font-semibold">{title}</p>
        <p className="text-sm text-ink-muted">{text}</p>
      </div>
      <div className="shrink-0">{action}</div>
    </div>
  );
}

function DeleteDataDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { user } = useAuth();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const [sure, setSure] = useState(false);
  const run = useMutation({
    mutationFn: api.deleteMyData,
    onSuccess: () => {
      if (user) for (const key of userFlags(user.id)) localStorage.removeItem(key);
      // Everything cached for this user is stale; keep who is signed in and the server's sign-in options.
      void qc.resetQueries({ predicate: (q) => q.queryKey[0] !== "me" && q.queryKey[0] !== AUTH_CONFIG_KEY });
      setSure(false);
      onClose();
      toast("Your data was deleted");
      navigate("/profile");
    },
  });
  return (
    <ConfirmDialog
      open={open}
      onClose={onClose}
      busy={run.isPending}
      testId="delete-data-dialog"
      title="Delete my data?"
      deleted={["Your uploaded CVs and the files stored from them", "Your facts, preferences and suggested roles", "Your matches, applications, notes and feedback", "Your assistant questions and the jobs you checked"]}
      kept={["Your account and how you sign in", "The public job listings, which are shared by everyone"]}
      onReset={() => {
        setSure(false);
        run.reset();
      }}
    >
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1 h-4 w-4" checked={sure} onChange={(e) => setSure(e.target.checked)} data-testid="delete-data-check" />
        I understand this can't be undone.
      </label>
      <ErrorBox error={run.error} />
      <DialogButtons
        busy={run.isPending}
        disabled={!sure}
        label="Delete my data"
        busyLabel="Deleting…"
        testId="delete-data-confirm"
        onConfirm={() => run.mutate()}
      />
    </ConfirmDialog>
  );
}

function DeleteAccountDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const run = useMutation({
    mutationFn: api.deleteMyAccount,
    onSuccess: () => {
      onClose();
      logout();
      navigate("/login", { replace: true });
    },
  });
  return (
    <ConfirmDialog
      open={open}
      onClose={onClose}
      busy={run.isPending}
      testId="delete-account-dialog"
      title="Delete my account?"
      deleted={["Everything in “Delete my data”", "Your account, so you can't sign in again", "Nothing is kept except the public job listings"]}
      kept={[]}
      onReset={() => {
        setTyped("");
        run.reset();
      }}
    >
      <label className="flex flex-col gap-1 text-sm">
        <span>
          Type <strong>{CONFIRM_WORD}</strong> to confirm.
        </span>
        <input
          className={inputClass}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          autoComplete="off"
          data-testid="delete-account-input"
        />
      </label>
      <ErrorBox error={run.error} />
      <DialogButtons
        busy={run.isPending}
        disabled={typed !== CONFIRM_WORD}
        label="Delete my account"
        busyLabel="Deleting…"
        testId="delete-account-confirm"
        onConfirm={() => run.mutate()}
      />
    </ConfirmDialog>
  );
}

function ConfirmDialog({
  open,
  onClose,
  onReset,
  busy,
  testId,
  title,
  deleted,
  kept,
  children,
}: {
  open: boolean;
  onClose: () => void;
  onReset: () => void;
  busy: boolean;
  testId: string;
  title: string;
  deleted: string[];
  kept: string[];
  children: ReactNode;
}) {
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(o) => {
        if (o || busy) return; // no closing while the server is working
        onReset();
        onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="anim-scrim fixed inset-0 z-30 bg-scrim" />
        <Dialog.Content
          data-testid={testId}
          aria-describedby={`${testId}-desc`}
          className="fixed top-1/2 left-1/2 z-40 flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 flex-col gap-3 overflow-y-auto rounded-xl border border-line bg-card p-5 shadow-card"
        >
          <Dialog.Title className="flex items-center gap-2 text-lg font-bold text-bad">
            <Icon name="alert" size={20} />
            {title}
          </Dialog.Title>
          <div id={`${testId}-desc`} className="flex flex-col gap-3 text-sm">
            <div>
              <p className="font-semibold">This deletes</p>
              <ul className="list-disc pl-5 text-ink-muted">
                {deleted.map((d) => (
                  <li key={d}>{d}</li>
                ))}
              </ul>
            </div>
            {kept.length > 0 && (
              <div>
                <p className="font-semibold">This keeps</p>
                <ul className="list-disc pl-5 text-ink-muted">
                  {kept.map((k) => (
                    <li key={k}>{k}</li>
                  ))}
                </ul>
              </div>
            )}
            <p className="font-semibold">This can't be undone.</p>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function DialogButtons({
  busy,
  disabled,
  label,
  busyLabel,
  testId,
  onConfirm,
}: {
  busy: boolean;
  disabled: boolean;
  label: string;
  busyLabel: string;
  testId: string;
  onConfirm: () => void;
}) {
  return (
    <div className="flex flex-wrap justify-end gap-2">
      <Dialog.Close asChild>
        <Button disabled={busy} data-testid={`${testId}-cancel`}>
          Cancel
        </Button>
      </Dialog.Close>
      <Button variant="danger" disabled={disabled || busy} onClick={onConfirm} data-testid={testId} aria-busy={busy}>
        {busy && <Icon name="loader" size={16} className="animate-spin" />}
        {busy ? busyLabel : label}
      </Button>
    </div>
  );
}
