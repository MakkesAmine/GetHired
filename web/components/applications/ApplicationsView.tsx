"use client";

import { DndContext, KeyboardSensor, PointerSensor, TouchSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import { api as browserApi } from "@/lib/api/browser";
import type { Api, ApplicationStatus, ApplicationSummary } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { dueState, matchesSearch, STATUSES, todayIso } from "@/lib/applications";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";

export type ApplicationsApi = Pick<Api, "listApplications" | "updateApplication">;

interface Props {
  lang: Locale;
  dict: Dictionary["applications"];
  errors: Dictionary["errors"];
  /** Replaced in the tests. */
  client?: ApplicationsApi;
  today?: string;
}

type Loaded = { kind: "loading" } | { kind: "ready"; items: ApplicationSummary[] } | { kind: "failed"; message: string };
type Mode = "table" | "board";

// The view the person prefers, kept in this browser (a store, so that the first paint does not flicker).
const VIEW_KEY = "gethired:v1:applications-view";
const listeners = new Set<() => void>();
function savedMode(): Mode {
  try {
    return localStorage.getItem(VIEW_KEY) === "board" ? "board" : "table";
  } catch {
    return "table";
  }
}
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => listeners.delete(notify);
};
function keepMode(mode: Mode) {
  try {
    localStorage.setItem(VIEW_KEY, mode);
  } catch {
    // Storage blocked: the view just is not remembered.
  }
  listeners.forEach((notify) => notify());
}

export function ApplicationsView({ lang, dict, errors, client = browserApi, today = todayIso() }: Props) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const mode = useSyncExternalStore(subscribe, savedMode, () => "table" as Mode);

  useEffect(() => {
    let cancelled = false;
    client.listApplications().then(
      ({ items }) => !cancelled && setLoaded({ kind: "ready", items }),
      (error: unknown) => !cancelled && setLoaded({ kind: "failed", message: describeError(error, errors) }),
    );
    return () => {
      cancelled = true;
    };
  }, [client, errors, attempt]);

  /** The card moves at once; if the server refuses, it goes back where it was. */
  async function move(id: string, status: ApplicationStatus) {
    if (loaded.kind !== "ready") return;
    const before = loaded.items.find((item) => item.id === id);
    if (!before || before.status === status) return;
    const put = (next: ApplicationStatus) =>
      setLoaded((current) =>
        current.kind === "ready" ? { kind: "ready", items: current.items.map((item) => (item.id === id ? { ...item, status: next } : item)) } : current,
      );
    setProblem(null);
    put(status);
    try {
      await client.updateApplication(id, { status });
    } catch (error) {
      put(before.status);
      setProblem(describeError(error, errors));
    }
  }

  const shown = loaded.kind === "ready" ? loaded.items.filter((item) => matchesSearch(item, query)) : [];

  return (
    <section className="step page wide">
      <div className="pagehead">
        <div>
          <h1>{dict.title}</h1>
          <p className="sub">{dict.lead}</p>
        </div>
        <Link className="btn" href={`/${lang}/applications/new`}>
          {dict.add}
        </Link>
      </div>

      {loaded.kind === "loading" ? <div className="card panel skeleton" style={{ minHeight: 280 }} aria-busy="true" /> : null}
      {loaded.kind === "failed" ? (
        <div className="card panel">
          <p className="alert" role="alert">
            {loaded.message}
          </p>
          <button
            className="btn"
            type="button"
            style={{ marginTop: 16 }}
            onClick={() => {
              setLoaded({ kind: "loading" });
              setAttempt((value) => value + 1);
            }}
          >
            {dict.retry}
          </button>
        </div>
      ) : null}

      {loaded.kind === "ready" && loaded.items.length === 0 ? (
        <div className="card panel empty">
          <p>{dict.empty}</p>
          <Link className="btn" href={`/${lang}/applications/new`}>
            {dict.add}
          </Link>
        </div>
      ) : null}

      {loaded.kind === "ready" && loaded.items.length > 0 ? (
        <>
          <div className="toolbar">
            <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={dict.search} aria-label={dict.search} />
            <div className="seg" role="group" aria-label={dict.viewLabel}>
              {(["table", "board"] as const).map((key) => (
                <button key={key} type="button" aria-pressed={mode === key} onClick={() => keepMode(key)}>
                  {dict[key]}
                </button>
              ))}
            </div>
          </div>
          {problem ? (
            <p className="alert" role="alert">
              {problem}
            </p>
          ) : null}
          {shown.length === 0 ? <p className="sub">{dict.noResult}</p> : null}
          {shown.length > 0 && mode === "table" ? <Table lang={lang} dict={dict} items={shown} today={today} onMove={move} /> : null}
          {shown.length > 0 && mode === "board" ? <Board lang={lang} dict={dict} items={shown} today={today} onMove={move} /> : null}
        </>
      ) : null}
    </section>
  );
}

interface ListProps {
  lang: Locale;
  dict: Dictionary["applications"];
  items: ApplicationSummary[];
  today: string;
  onMove: (id: string, status: ApplicationStatus) => void;
}

const day = (value: string | null, lang: Locale) =>
  value ? new Intl.DateTimeFormat(lang, { day: "numeric", month: "short" }).format(new Date(`${value}T00:00:00`)) : "—";

function DueBadge({ item, today, dict, lang }: { item: ApplicationSummary; today: string; dict: Dictionary["applications"]; lang: Locale }) {
  const state = dueState(item.nextActionOn, item.status, today);
  if (state === "none" && !item.nextAction) return null;
  return (
    <span className="due">
      {item.nextAction}
      {item.nextActionOn ? <time dateTime={item.nextActionOn}> · {day(item.nextActionOn, lang)}</time> : null}
      {state === "overdue" ? <b className="late">{dict.overdue}</b> : null}
      {state === "today" ? <b className="now">{dict.today}</b> : null}
    </span>
  );
}

function StatusSelect({ item, dict, onMove }: { item: ApplicationSummary; dict: Dictionary["applications"]; onMove: ListProps["onMove"] }) {
  return (
    <select
      className={`status status-${item.status}`}
      value={item.status}
      onChange={(event) => onMove(item.id, event.target.value as ApplicationStatus)}
      aria-label={format(dict.moveTo, { company: item.company })}
      onPointerDown={(event) => event.stopPropagation()} // choosing a status is not dragging the card
      onKeyDown={(event) => event.stopPropagation()}
    >
      {STATUSES.map((status) => (
        <option key={status} value={status}>
          {dict.statuses[status]}
        </option>
      ))}
    </select>
  );
}

function Table({ lang, dict, items, today, onMove }: ListProps) {
  return (
    <div className="card tablewrap">
      <table>
        <thead>
          <tr>
            <th scope="col">{dict.company}</th>
            <th scope="col">{dict.status}</th>
            <th scope="col">{dict.appliedOn}</th>
            <th scope="col">{dict.nextAction}</th>
            <th scope="col">{dict.score}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id}>
              <th scope="row">
                <Link href={`/${lang}/applications/${item.id}`}>
                  <b>{item.company}</b>
                  <span>{item.title}</span>
                </Link>
              </th>
              <td>
                <StatusSelect item={item} dict={dict} onMove={onMove} />
              </td>
              <td>{day(item.appliedOn, lang)}</td>
              <td>
                <DueBadge item={item} today={today} dict={dict} lang={lang} />
              </td>
              <td>{item.matchScore === null ? "—" : <span className="score">{item.matchScore}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Board({ lang, dict, items, today, onMove }: ListProps) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 8 } }), // a click stays a click
    useSensor(TouchSensor, { activationConstraint: { delay: 180, tolerance: 8 } }), // a swipe still scrolls
    useSensor(KeyboardSensor),
  );
  const ended = ({ active, over }: DragEndEvent) => over && onMove(String(active.id), String(over.id) as ApplicationStatus);
  return (
    <DndContext sensors={sensors} onDragEnd={ended}>
      <div className="board">
        {STATUSES.map((status) => {
          const cards = items.filter((item) => item.status === status);
          return (
            <Column key={status} status={status} title={dict.statuses[status]} count={cards.length}>
              {cards.map((item) => (
                <Card key={item.id} item={item} lang={lang} dict={dict} today={today} onMove={onMove} />
              ))}
            </Column>
          );
        })}
      </div>
    </DndContext>
  );
}

function Column({ status, title, count, children }: { status: ApplicationStatus; title: string; count: number; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: status });
  return (
    <section ref={setNodeRef} className={`column${isOver ? " over" : ""}`} aria-label={`${title} (${count})`}>
      <h2>
        <i className={`dot status-${status}`} aria-hidden="true" />
        {title} <span>{count}</span>
      </h2>
      {children}
    </section>
  );
}

function Card({ item, lang, dict, today, onMove }: { item: ApplicationSummary } & Omit<ListProps, "items">) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: item.id });
  const style = transform ? { transform: `translate(${transform.x}px, ${transform.y}px) rotate(1.5deg)` } : undefined;
  return (
    <article ref={setNodeRef} className={`appcard${isDragging ? " dragging" : ""}`} style={style} {...listeners} {...attributes}>
      <Link href={`/${lang}/applications/${item.id}`} onPointerDown={(event) => event.stopPropagation()}>
        <b>{item.company}</b>
      </Link>
      <span>{item.title}</span>
      <DueBadge item={item} today={today} dict={dict} lang={lang} />
      <div className="appcard-foot">
        <StatusSelect item={item} dict={dict} onMove={onMove} />
        {item.matchScore === null ? null : <span className="score">{item.matchScore}</span>}
      </div>
    </article>
  );
}
