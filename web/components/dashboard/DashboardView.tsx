"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api as browserApi } from "@/lib/api/browser";
import type { Api, ApplicationStats } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";
import { dueState, todayIso } from "@/lib/applications";
import type { Locale } from "@/lib/i18n/config";
import type { Dictionary } from "@/lib/i18n/dictionaries";
import { format } from "@/lib/i18n/format";
import { useCountUp } from "@/lib/useCountUp";

export type DashboardApi = Pick<Api, "getStats">;

interface Props {
  lang: Locale;
  dict: Dictionary["dashboard"];
  applications: Dictionary["applications"];
  errors: Dictionary["errors"];
  client?: DashboardApi;
  today?: string;
}

type Loaded = { kind: "loading" } | { kind: "ready"; stats: ApplicationStats } | { kind: "failed"; message: string };

function Tile({ label, value, id }: { label: string; value: number; id: string }) {
  const shown = useCountUp(value, 900);
  return (
    <div className="card tile" data-testid={id}>
      <strong>{shown}</strong>
      <span>{label}</span>
    </div>
  );
}

/** The sent applications of each of the last weeks, as bars (drawn here: no charting library). */
function Weekly({ weekly, dict, lang }: { weekly: ApplicationStats["weekly"]; dict: Dictionary["dashboard"]; lang: Locale }) {
  const most = Math.max(1, ...weekly.map((week) => week.applied));
  const date = new Intl.DateTimeFormat(lang, { day: "numeric", month: "short" });
  return (
    <div className="weekly" role="img" aria-label={dict.weeklyTitle}>
      {weekly.map((week, index) => {
        const label = date.format(new Date(`${week.weekStart}T00:00:00`));
        return (
          <div key={week.weekStart} data-testid="week" title={format(dict.weekOf, { date: label, count: week.applied })}>
            <b>{week.applied || ""}</b>
            <i style={{ ["--h" as string]: week.applied / most, animationDelay: `${index * 40}ms` }} />
            <span>{label}</span>
          </div>
        );
      })}
    </div>
  );
}

export function DashboardView({ lang, dict, applications, errors, client = browserApi, today = todayIso() }: Props) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    client.getStats().then(
      (stats) => !cancelled && setLoaded({ kind: "ready", stats }),
      (error: unknown) => !cancelled && setLoaded({ kind: "failed", message: describeError(error, errors) }),
    );
    return () => {
      cancelled = true;
    };
  }, [client, errors]);

  return (
    <section className="step page wide">
      <div className="pagehead">
        <div>
          <h1>{dict.title}</h1>
          <p className="sub">{dict.lead}</p>
        </div>
        <Link className="btn ghost" href={`/${lang}/applications`}>
          {applications.title}
        </Link>
      </div>

      {loaded.kind === "loading" ? <div className="card panel skeleton" style={{ minHeight: 320 }} aria-busy="true" /> : null}
      {loaded.kind === "failed" ? (
        <p className="alert" role="alert">
          {loaded.message}
        </p>
      ) : null}
      {loaded.kind === "ready" ? <Board stats={loaded.stats} lang={lang} dict={dict} applications={applications} today={today} /> : null}
    </section>
  );
}

function Board({ stats, lang, dict, applications, today }: {
  stats: ApplicationStats;
  lang: Locale;
  dict: Dictionary["dashboard"];
  applications: Dictionary["applications"];
  today: string;
}) {
  if (stats.total === 0) {
    return (
      <div className="card panel empty">
        <p>{dict.empty}</p>
        <Link className="btn" href={`/${lang}/applications/new`}>
          {applications.add}
        </Link>
      </div>
    );
  }
  const { applied, interview, offer } = stats.funnel;
  const share = (count: number) => (applied ? Math.round((100 * count) / applied) : 0);
  const steps = [
    { key: "applied", label: dict.applied, value: applied },
    { key: "interview", label: dict.interview, value: interview },
    { key: "offer", label: dict.offer, value: offer },
  ];
  return (
    <>
      <div className="tiles">
        <Tile id="total" label={dict.total} value={stats.total} />
        <Tile id="applied" label={dict.applied} value={applied} />
        <Tile id="interview" label={dict.interview} value={interview} />
        <Tile id="offer" label={dict.offer} value={offer} />
      </div>
      <div className="split">
        <div className="card panel" data-spot>
          <h2>{dict.funnelTitle}</h2>
          <ol className="funnel">
            {steps.map((step, index) => (
              <li key={step.key}>
                <span>{step.label}</span>
                <div className="bar-track">
                  <div className="bar-fill live" style={{ ["--w" as string]: applied ? step.value / applied : 0, transitionDelay: `${index * 120}ms` }} />
                </div>
                <b>{step.value}</b>
                <small>{index === 0 ? "" : format(dict.rate, { rate: share(step.value) })}</small>
              </li>
            ))}
          </ol>
        </div>
        <div className="card panel" data-spot>
          <h2>{dict.weeklyTitle}</h2>
          <Weekly weekly={stats.weekly} dict={dict} lang={lang} />
        </div>
        <div className="card panel" data-spot>
          <h2>{dict.upcomingTitle}</h2>
          {stats.upcoming.length === 0 ? (
            <p className="sub">{dict.upcomingNone}</p>
          ) : (
            <ul className="upcoming">
              {stats.upcoming.map((item) => {
                const state = dueState(item.nextActionOn, item.status, today);
                return (
                  <li key={item.id}>
                    <Link href={`/${lang}/applications/${item.id}`}>
                      <b>{item.company}</b> <span>{item.nextAction || item.title}</span>
                    </Link>
                    <time dateTime={item.nextActionOn}>
                      {new Intl.DateTimeFormat(lang, { day: "numeric", month: "short" }).format(new Date(`${item.nextActionOn}T00:00:00`))}
                    </time>
                    {state === "overdue" ? <b className="late">{applications.overdue}</b> : null}
                    {state === "today" ? <b className="now">{applications.today}</b> : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <div className="card panel" data-spot>
          <h2>{dict.average}</h2>
          {stats.averageMatch === null ? <p className="sub">{dict.averageNone}</p> : <p className="bigscore">{stats.averageMatch}</p>}
        </div>
      </div>
    </>
  );
}
