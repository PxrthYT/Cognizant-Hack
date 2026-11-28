// Priority dispatch: the dispatcher picks a street that needs cleaning first (e.g. it
// hosted an event yesterday) and sends a robot to it ahead of the normal schedule.
import { BatteryWarning, MapPin, Plus, Search, Siren, Undo2, Zap } from "lucide-react";
import { useMemo, useState } from "react";
import { Button, Dialog, Empty, Panel, Pill, Progress, Segmented, inputCls } from "@/components/ui";
import { RobotStatusPill, SegmentStatusPill } from "@/components/common/status";
import { bounds } from "@/components/inspector/Inspector";
import { LEVEL_RANK, fmtT } from "@/sim/engine";
import { priorityView } from "@/sim/selectors";
import type { LngLat, PriorityLevel, PriorityRequest } from "@/sim/types";
import { useEngine, useSim } from "@/store/sim";
import { toast } from "@/store/toast";
import { useUi, type PriorityPrefill } from "@/store/ui";
import { PRIORITY_COLOR, cn } from "@/lib/utils";

const REASONS = ["Event yesterday", "Festival or parade", "Market day", "Storm debris", "Resident complaints", "Other"];

export function LevelPill({ level }: { level: PriorityLevel }) {
  return <Pill color={PRIORITY_COLOR[level]} pulse={level === "urgent"}>{level === "urgent" ? "Urgent" : "High"}</Pill>;
}

const debrisLabel = (d: number) => (d > 0.7 ? "Heavy" : d > 0.4 ? "Moderate" : "Light");

// ---------------------------------------------------------------- dialog
export function PriorityDispatchDialog() {
  const draft = useUi((s) => s.priorityDraft);
  const close = useUi((s) => s.closePriority);
  if (!draft) return null;
  return <PriorityForm key={draft.seq} {...draft} onClose={close} />;
}

function PriorityForm({ segmentId, robotId, onClose, ...pre }: PriorityPrefill & { onClose: () => void }) {
  const sim = useEngine();
  const act = useSim((x) => x.act);
  const flyTo = useUi((x) => x.flyTo);
  const s = sim.s;
  const initialStreet = pre.street ?? (segmentId ? s.segments[segmentId]?.street ?? "" : "");
  const [street, setStreet] = useState(initialStreet);
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string[]>(() => {
    if (pre.street) return s.segmentOrder.filter((id) => s.segments[id].street === pre.street && !sim.segmentPriorityBlock(s.segments[id]));
    if (segmentId) return [segmentId];
    return [];
  });
  const [level, setLevel] = useState<PriorityLevel>(pre.level ?? "high");
  const [reason, setReason] = useState(pre.reason && REASONS.includes(pre.reason) ? pre.reason : REASONS[0]);
  const [note, setNote] = useState(pre.note ?? "");
  const [interrupt, setInterrupt] = useState(pre.interrupt ?? false);
  const [robotChoice, setRobotChoice] = useState<string | null>(robotId ?? null);

  const streets = useMemo(() => {
    const by = new Map<string, string[]>();
    for (const id of s.segmentOrder) {
      const g = s.segments[id];
      by.set(g.street, [...(by.get(g.street) ?? []), id]);
    }
    return [...by.entries()].map(([name, ids]) => ({ name, ids })).sort((a, b) => a.name.localeCompare(b.name));
  }, [s.segmentOrder, s.segments]);

  const q = query.trim().toLowerCase();
  const shown = q ? streets.filter((x) => x.name.toLowerCase().includes(q) || x.ids.some((id) => s.segments[id].name.toLowerCase().includes(q))) : streets;
  const blocks = streets.find((x) => x.name === street)?.ids ?? [];

  const pickStreet = (name: string) => {
    setStreet(name);
    const ids = streets.find((x) => x.name === name)?.ids ?? [];
    setPicked(ids.filter((id) => !sim.segmentPriorityBlock(s.segments[id])));
  };

  const cands = picked.length ? sim.priorityCandidates(picked, level, interrupt) : [];
  const eligible = cands.filter((c) => c.eligible);
  const chosen = cands.find((c) => c.robotId === robotChoice && c.eligible) ?? eligible[0];
  const robot = chosen ? s.robots[chosen.robotId] : undefined;
  const meters = picked.length ? sim.priorityMeters(picked) : 0;
  const cleanSec = robot ? meters / robot.speedClean + picked.length * 60 : 0;
  const err = !picked.length ? "Pick a street and at least one block" : !chosen ? "No robot is available" : sim.checkPriority({ segmentIds: picked, robotId: chosen.robotId });
  const recleaned = picked.map((id) => s.segments[id]).filter((g) => g.cleanedAt !== null);
  const fullReason = reason === "Other" ? note.trim() || "Dispatcher request" : reason;
  const label = blocks.length && picked.length === blocks.length ? street : picked.length === 1 ? s.segments[picked[0]].name : `${street} (${picked.length} of ${blocks.length} blocks)`;

  const dispatch = () => {
    if (!chosen || err) return;
    const id = act((x) => x.dispatchPriority({ segmentIds: picked, robotId: chosen.robotId, level, reason: fullReason, note: reason === "Other" ? undefined : note, interrupt, street: label }));
    if (!id) return toast("Priority dispatch failed", "The street or robot changed. Check and try again.", "warning");
    toast(`Priority sent · ${label}`, `${chosen.robotId} arrives about ${fmtT(chosen.eta)}${interrupt ? " (current street paused)" : ""}`, "success");
    flyTo({ bounds: bounds(picked.flatMap((x) => s.segments[x].coords) as LngLat[]) });
    onClose();
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()} width={900} title={<span className="inline-flex items-center gap-2"><Siren size={15} style={{ color: PRIORITY_COLOR.urgent }} />Priority dispatch</span>}
      description="Send a robot to a street that needs cleaning before the rest of its schedule. Priority work jumps the robot's queue: urgent before high, both before routine streets.">
      <div className="grid grid-cols-[260px_minmax(0,1fr)] gap-4">
        {/* 1. street */}
        <div className="flex min-h-0 flex-col">
          <div className="label mb-1">1 · Street</div>
          <div className="relative">
            <Search size={13} className="pointer-events-none absolute left-2.5 top-2.5 text-ink-3" />
            <input autoFocus={!segmentId} className={cn(inputCls, "pl-7")} placeholder="Search streets…" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          <div className="mt-1.5 h-[420px] space-y-0.5 overflow-y-auto rounded-lg border border-line bg-surface p-1">
            {shown.map((x) => {
              const segs = x.ids.map((id) => s.segments[id]);
              const debris = Math.max(...segs.map((g) => g.debris));
              const active = segs.some((g) => g.priorityRequestId && s.priorityRequests[g.priorityRequestId]?.status === "active");
              return (
                <button key={x.name} type="button" onClick={() => pickStreet(x.name)}
                  className={cn("flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-elevated", street === x.name && "bg-elevated shadow-[inset_2px_0_0_#f472b6]")}>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px]">{x.name}</div>
                    <div className="text-[10.5px] text-ink-3">{x.ids.length} block{x.ids.length > 1 ? "s" : ""} · {debrisLabel(debris)} debris</div>
                  </div>
                  {active && <span className="rounded px-1 text-[9.5px] font-bold uppercase" style={{ color: PRIORITY_COLOR.high, background: `${PRIORITY_COLOR.high}22` }}>Priority</span>}
                  <span className="h-1.5 w-8 overflow-hidden rounded-full bg-line"><span className="block h-full" style={{ width: `${debris * 100}%`, background: debris > 0.7 ? "#f59e0b" : "#7dd3fc" }} /></span>
                </button>
              );
            })}
            {!shown.length && <Empty>No street matches.</Empty>}
          </div>
        </div>

        <div className="min-w-0 space-y-4">
          {/* 2. blocks */}
          <div>
            <div className="label mb-1">2 · Blocks to clean {street && <span className="normal-case tracking-normal text-ink-3">· {street}</span>}</div>
            {!street && <div className="rounded-lg border border-dashed border-line-2 px-3 py-4 text-center text-[12px] text-ink-3">Choose a street on the left.</div>}
            <div className="space-y-1">
              {blocks.map((id) => {
                const g = s.segments[id];
                const why = sim.segmentPriorityBlock(g, chosen?.robotId);
                const on = picked.includes(id);
                return (
                  <label key={id} className={cn("flex cursor-pointer items-center gap-2 rounded-md border border-line bg-panel-2 px-2.5 py-1.5", why && !on && "cursor-not-allowed opacity-50")}>
                    <input type="checkbox" className="accent-pink-400" checked={on} disabled={!!why && !on}
                      onChange={(e) => setPicked(e.target.checked ? [...picked, id] : picked.filter((x) => x !== id))} />
                    <span className="min-w-0 flex-1 truncate text-[12.5px]">{g.name}</span>
                    {why ? <span className="text-[11px] text-warn">{why}</span> : (
                      <>
                        <span className="num text-[11px] text-ink-3">{Math.round(g.length)} m · {g.robotId}</span>
                        <SegmentStatusPill status={sim.segmentStatus(g)} />
                      </>
                    )}
                  </label>
                );
              })}
            </div>
            {recleaned.length > 0 && <div className="mt-1.5 text-[11px] text-ink-3">{recleaned.map((g) => g.name).join(", ")} {recleaned.length > 1 ? "were" : "was"} cleaned earlier today and will be cleaned again.</div>}
          </div>

          {/* 3. why and how urgent */}
          <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-4">
            <div>
              <div className="label mb-1">3 · Reason</div>
              <div className="flex flex-wrap gap-1">
                {REASONS.map((x) => (
                  <button key={x} type="button" onClick={() => setReason(x)}
                    className={cn("h-6 rounded-full border px-2.5 text-[11.5px]", reason === x ? "border-pink-400/60 bg-pink-400/15 text-ink" : "border-line-2 text-ink-3 hover:text-ink-2")}>{x}</button>
                ))}
              </div>
              <input className={cn(inputCls, "mt-1.5")} placeholder={reason === "Other" ? "Describe the reason" : "Note (optional), e.g. concert at the park, heavy litter near the stage"} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div className="space-y-2">
              <div>
                <div className="label mb-1">Level</div>
                <Segmented value={level} onChange={setLevel} options={[{ value: "high", label: "High", title: "Ahead of routine work" }, { value: "urgent", label: "Urgent", title: "Ahead of routine and high-priority work" }]} />
              </div>
              <div>
                <div className="label mb-1">Start</div>
                <Segmented value={interrupt ? "now" : "next"} onChange={(v) => setInterrupt(v === "now")}
                  options={[{ value: "next", label: "After current street", title: "The robot finishes the street it is on, then goes" }, { value: "now", label: "Interrupt now", title: "The robot stops its current street, keeps the progress, and resumes it afterwards" }]} />
              </div>
            </div>
          </div>

          {/* 4. robot */}
          <div>
            <div className="mb-1 flex items-center"><span className="label">4 · Robot</span><span className="ml-auto text-[10.5px] text-ink-3">Ranked by estimated arrival. Rules, not ML.</span></div>
            {!picked.length && <div className="rounded-lg border border-dashed border-line-2 px-3 py-3 text-center text-[12px] text-ink-3">Select blocks to see which robots can go.</div>}
            <div className="space-y-1">
              {eligible.slice(0, 5).map((c, i) => {
                const r = s.robots[c.robotId];
                const sel = chosen?.robotId === c.robotId;
                return (
                  <button key={c.robotId} type="button" onClick={() => setRobotChoice(c.robotId)}
                    className={cn("flex w-full items-center gap-2.5 rounded-lg border px-2.5 py-1.5 text-left", sel ? "border-pink-400/60 bg-pink-400/10" : "border-line hover:border-line-2 hover:bg-elevated")}>
                    <span className={cn("h-3 w-3 shrink-0 rounded-full border", sel ? "border-pink-400 bg-pink-400" : "border-line-2")} />
                    <span className="mono w-12 text-[12px] font-semibold">{c.robotId}</span>
                    <RobotStatusPill status={r.status} />
                    <span className="min-w-0 flex-1 truncate text-[11.5px] text-ink-3" title={c.state}>{c.state}</span>
                    {c.shortBattery && <BatteryWarning size={13} className="text-warn" aria-label="Battery may run short" />}
                    <span className="num w-14 text-right text-[11px] text-ink-3">{(c.distanceM / 1000).toFixed(1)} km</span>
                    <span className="num w-[70px] text-right text-[11.5px]">ETA {fmtT(c.eta)}</span>
                    {i === 0 && <span className="rounded px-1 text-[9.5px] font-bold uppercase text-accent">Best</span>}
                  </button>
                );
              })}
            </div>
            {picked.length > 0 && cands.length > eligible.length && (
              <div className="mt-1 text-[11px] text-ink-3">Not available: {cands.filter((c) => !c.eligible).map((c) => c.blockedReason).join(" · ")}</div>
            )}
          </div>

          {/* summary */}
          <div className="flex items-center gap-3 rounded-lg border border-line bg-panel-2 px-3 py-2.5">
            <div className="min-w-0 flex-1 text-[12px]">
              {chosen && robot ? (
                <>
                  <div><span className="font-semibold">{label || "-"}</span> · {(meters / 1000).toFixed(2)} km · about {Math.round(cleanSec / 60)} min of cleaning</div>
                  <div className="text-ink-3">
                    {chosen.robotId} arrives about {fmtT(chosen.eta)}, done about {fmtT(chosen.eta + cleanSec)} · {Math.max(0, Math.round(chosen.batteryAfter))}% battery left after
                    {interrupt && robot.currentSegmentId && !picked.includes(robot.currentSegmentId) ? ` · ${s.segments[robot.currentSegmentId].name} resumes afterwards` : ""}
                  </div>
                  {chosen.shortBattery && <div className="text-warn">Battery may run short. The robot will return to charge mid-job and finish afterwards.</div>}
                </>
              ) : <span className="text-ink-3">{err}</span>}
            </div>
            <Button onClick={onClose}>Cancel</Button>
            <Button variant="primary" disabled={!!err} title={err ?? undefined} onClick={dispatch}><Zap size={13} />Dispatch {level === "urgent" ? "urgent" : "priority"} clean</Button>
          </div>
        </div>
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------- queue panel
export function PriorityQueuePanel({ onHighlight, className }: { onHighlight?: (ids: string[]) => void; className?: string }) {
  const sim = useEngine();
  const act = useSim((x) => x.act);
  const { openPriority, select, flyTo } = useUi.getState();
  const s = sim.s;
  const reqs = s.priorityOrder.map((id) => s.priorityRequests[id]);
  const active = reqs.filter((r) => r.status === "active").sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level] || a.createdAt - b.createdAt);
  const closed = reqs.filter((r) => r.status !== "active").reverse().slice(0, 6);
  const show = (req: PriorityRequest) => {
    if (onHighlight) onHighlight(req.segmentIds);
    flyTo({ bounds: bounds(req.segmentIds.flatMap((id) => s.segments[id].coords) as LngLat[]) });
  };
  return (
    <Panel title={`Priority streets (${active.length})`} icon={<Siren size={14} />} className={className}
      sub="Dispatcher orders that jump the robots' queues"
      actions={<Button size="xs" variant="primary" onClick={() => openPriority()}><Plus size={12} />Prioritize street</Button>}>
      <div className="space-y-2 p-2.5">
        {!active.length && <Empty>No priority streets. Use this when a street needs cleaning first, for example after an event.</Empty>}
        {active.map((req) => {
          const v = priorityView(sim, req);
          return (
            <div key={req.id} className="rounded-lg border bg-panel-2 p-3" style={{ borderColor: `${PRIORITY_COLOR[req.level]}55` }}>
              <div className="flex items-center gap-2">
                <LevelPill level={req.level} />
                <Pill color={v.color}>{v.label}</Pill>
                <span className="mono ml-auto text-[10.5px] text-ink-3">{req.id} · {fmtT(req.createdAt)}</span>
              </div>
              <button type="button" className="mt-1.5 block text-left text-[13px] font-semibold hover:text-accent" onClick={() => select({ kind: "segment", id: req.segmentIds[0] })}>{req.street}</button>
              <div className="text-[11.5px] text-ink-2">{req.reason}{req.note ? ` · ${req.note}` : ""}</div>
              <div className="mt-1 text-[11.5px] text-ink-3">{v.detail}{v.eta ? ` · ETA ${fmtT(v.eta)}` : ""}</div>
              <Progress value={v.progress} color={PRIORITY_COLOR[req.level]} className="mt-2" />
              <div className="mt-2.5 flex gap-1.5">
                <Button size="xs" onClick={() => show(req)}><MapPin size={12} />Show on map</Button>
                <Button size="xs" variant="ghost" onClick={() => select({ kind: "robot", id: req.robotId })}>{req.robotId}</Button>
                <Button size="xs" variant="ghost" className="ml-auto" title="Keep the street scheduled but move it to the back of the robot's queue"
                  onClick={() => { act((x) => x.releasePriority(req.id)); toast("Priority released", `${req.street} returns to normal order`, "info"); }}>
                  <Undo2 size={12} />Release
                </Button>
              </div>
            </div>
          );
        })}
        {closed.length > 0 && <div className="label px-1 pt-1">Closed</div>}
        {closed.map((req) => (
          <button key={req.id} type="button" onClick={() => show(req)} className="block w-full rounded-md px-2 py-1.5 text-left text-[11.5px] text-ink-3 hover:bg-elevated">
            <span className="text-ink-2">{req.street}</span> · {req.robotId} · {req.outcome}
          </button>
        ))}
      </div>
    </Panel>
  );
}
