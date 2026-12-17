// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AskedQuestion, NextQuestion, QuizResult, QuizState } from "@/lib/api/client";
import { ApiError } from "@/lib/api/errors";
import fr from "@/messages/fr";

import { QuizView, type Follow, type Progress, type QuizApi } from "./QuizView";

vi.mock("next/link", () => ({ default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a> }));

const state = (more: Partial<QuizState> = {}): QuizState => ({
  id: "q-1", language: "fr", status: "ready", failure: null, quotaReached: false, skills: ["Python", "SQL"],
  plannedCount: 2, preparedCount: 2, answeredCount: 0, finished: false,
  createdAt: "2026-12-16T00:00:00Z", expiresAt: "2026-12-17T00:00:00Z", ...more,
});

const question = (number: number, more: Partial<AskedQuestion> = {}): AskedQuestion => ({
  number, skill: "Python", level: 1, stem: `Question numéro ${number} ?`, choices: ["un", "deux", "trois", "quatre"], secondsLeft: 60, ...more,
});

const asked = (number: number, more: Partial<AskedQuestion> = {}): NextQuestion => ({ state: "question", question: question(number, more) });
const finished: NextQuestion = { state: "finished" };

const result: QuizResult = {
  quizId: "q-1", right: 1, total: 2, limits: "Trois questions donnent une indication.", warning: "Questions écrites par une IA.",
  skills: [{ skill: "Python", right: 1, asked: 2, verdict: "partial", label: "à consolider" }],
  outcomes: [
    { number: 1, skill: "Python", level: 1, stem: "Question numéro 1 ?", yourChoice: "un", rightChoices: ["un"], right: true, late: false, explanation: "Parce que un." },
    { number: 2, skill: "Python", level: 2, stem: "Question numéro 2 ?", yourChoice: null, rightChoices: ["deux"], right: false, late: false, explanation: "Parce que deux." },
  ],
};

function fakeApi(over: Partial<Record<keyof QuizApi, unknown>> = {}) {
  return {
    getQuiz: vi.fn(async () => state()),
    nextQuestion: vi.fn(async (): Promise<NextQuestion> => finished),
    answer: vi.fn(async () => ({ number: 1, late: false, finished: false })),
    getResult: vi.fn(async () => result),
    reportQuestion: vi.fn(async () => {}),
    ...over,
  } as unknown as QuizApi & Record<keyof QuizApi, ReturnType<typeof vi.fn>>;
}

let push: ((progress: Progress) => void) | undefined;
const follow: Follow = (_id, onProgress) => {
  push = onProgress;
  return () => {
    push = undefined;
  };
};

/** Lets promises and timers run. */
const tick = (ms = 0) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

async function open(api: QuizApi) {
  render(<QuizView lang="fr" id="q-1" dict={fr.quiz} errors={fr.errors} client={api} follow={follow} />);
  await tick();
}

const click = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await tick();
};

beforeEach(() => {
  vi.useFakeTimers();
  push = undefined;
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the quiz", () => {
  it("shows what will be tested, and starts only once a question is ready", async () => {
    const api = fakeApi({ getQuiz: vi.fn(async () => state({ status: "preparing", preparedCount: 0, plannedCount: 6 })) });

    await open(api);

    expect(screen.getByText("Python")).toBeInTheDocument();
    expect(screen.getByText("Préparation des questions : 0 sur 6")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: fr.quiz.start })).toBeDisabled();
    await act(async () => push!({ status: "preparing", planned: 6, prepared: 1, quotaReached: false, failure: null }));
    expect(screen.getByText("Préparation des questions : 1 sur 6")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: fr.quiz.start })).toBeEnabled();
  });

  it("shows the skills once they are chosen, after the page was shown", async () => {
    await open(fakeApi({ getQuiz: vi.fn(async () => state({ status: "preparing", skills: [], preparedCount: 0, plannedCount: null })) }));

    await act(async () => push!({ status: "preparing", planned: 6, prepared: 0, quotaReached: false, failure: null, skills: ["SQL"] }));

    expect(screen.getByText("SQL")).toBeInTheDocument();
  });

  it("asks a question, sends the choice made, then asks the next one", async () => {
    const api = fakeApi({ nextQuestion: vi.fn().mockResolvedValueOnce(asked(1)).mockResolvedValueOnce(asked(2)) });
    await open(api);

    await click(fr.quiz.start);
    expect(screen.getByRole("heading", { name: "Question numéro 1 ?" })).toBeInTheDocument();
    await click(/trois/);

    expect(api.answer).toHaveBeenCalledWith("q-1", 1, 2);
    expect(screen.getByRole("heading", { name: "Question numéro 2 ?" })).toBeInTheDocument();
  });

  it.each([["b", 1], ["B", 1], ["4", 3], ["a", 0]])("takes the key %s as an answer", async (key, choice) => {
    const api = fakeApi({ nextQuestion: vi.fn().mockResolvedValueOnce(asked(1)).mockResolvedValue(finished) });
    await open(api);
    await click(fr.quiz.start);

    fireEvent.keyDown(window, { key });
    await tick();

    expect(api.answer).toHaveBeenCalledWith("q-1", 1, choice);
  });

  it("does not take a key with a modifier for an answer", async () => {
    const api = fakeApi({ nextQuestion: vi.fn().mockResolvedValue(asked(1)) });
    await open(api);
    await click(fr.quiz.start);

    fireEvent.keyDown(window, { key: "a", ctrlKey: true });
    fireEvent.keyDown(window, { key: "1", metaKey: true });
    await tick();

    expect(api.answer).not.toHaveBeenCalled();
  });

  it("counts the time of the server down, and sends no answer, once, when it is over", async () => {
    const api = fakeApi({ nextQuestion: vi.fn().mockResolvedValueOnce(asked(1, { secondsLeft: 30 })).mockResolvedValue(finished) });
    await open(api);
    await click(fr.quiz.start);

    expect(screen.getByRole("timer")).toHaveTextContent("30");
    await tick(10_000);
    expect(screen.getByRole("timer")).toHaveTextContent("20");
    await tick(25_000);

    expect(api.answer).toHaveBeenCalledTimes(1);
    expect(api.answer).toHaveBeenCalledWith("q-1", 1, null);
  });

  it("waits for a question that is being prepared, then shows it", async () => {
    const api = fakeApi({
      getQuiz: vi.fn(async () => state({ status: "preparing", preparedCount: 1, plannedCount: 6 })),
      nextQuestion: vi.fn().mockResolvedValueOnce({ state: "preparing", retryAfter: 2 }).mockResolvedValueOnce(asked(2)),
    });
    await open(api);

    await click(fr.quiz.start);
    expect(screen.getByText(fr.quiz.waiting)).toBeInTheDocument();
    await tick(2000);

    expect(screen.getByRole("heading", { name: "Question numéro 2 ?" })).toBeInTheDocument();
  });

  it("goes on when the answer was already taken (double send, another tab)", async () => {
    const api = fakeApi({
      nextQuestion: vi.fn().mockResolvedValueOnce(asked(1)).mockResolvedValueOnce(asked(2)),
      answer: vi.fn().mockRejectedValueOnce(new ApiError(409, "already_answered", "x")),
    });
    await open(api);
    await click(fr.quiz.start);

    await click(/un/);

    expect(screen.getByRole("heading", { name: "Question numéro 2 ?" })).toBeInTheDocument();
  });

  it("shows the error of a send that failed, and lets the person try again", async () => {
    const api = fakeApi({
      nextQuestion: vi.fn().mockResolvedValue(asked(1)),
      answer: vi.fn().mockRejectedValueOnce(new ApiError(502, "upstream_unavailable", "x")).mockResolvedValue({}),
    });
    await open(api);
    await click(fr.quiz.start);

    await click(/deux/);
    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.upstream_unavailable);
    await click(/deux/);

    expect(api.answer).toHaveBeenCalledTimes(2);
  });

  it("counts over the questions that could be written, when some could not", async () => {
    const api = fakeApi({
      getQuiz: vi.fn(async () => state({ status: "ready", plannedCount: 12, preparedCount: 10 })),
      nextQuestion: vi.fn(async () => asked(10)),
    });
    await open(api);

    expect(screen.getByText("10 questions prêtes.")).toBeInTheDocument();
    await click(fr.quiz.start);

    expect(screen.getByLabelText("Question 10 sur 10")).toBeInTheDocument();
  });

  it("shows the result at the end: score, what was right, and a way to report a question", async () => {
    const api = fakeApi({ getQuiz: vi.fn(async () => state({ finished: true, answeredCount: 2 })) });

    await open(api);
    await tick(2000);

    expect(screen.getByText("1 sur 2")).toBeInTheDocument();
    expect(screen.getByText(/à consolider/)).toBeInTheDocument();
    expect(screen.getByText("Parce que deux.")).toBeInTheDocument();
    expect(screen.getByText(fr.quiz.private)).toBeInTheDocument();
    expect(screen.getByText(result.warning)).toBeInTheDocument();
    await click(new RegExp(`${fr.quiz.report}.*1`));
    expect(api.reportQuestion).toHaveBeenCalledWith("q-1", 1);
  });

  it("does not draw a full bar for a skill with too few questions to tell", async () => {
    const few: QuizResult = { ...result, skills: [{ skill: "pandas", right: 1, asked: 1, verdict: "too_few", label: "trop peu de questions pour conclure" }] };
    const api = fakeApi({ getQuiz: vi.fn(async () => state({ finished: true })), getResult: vi.fn(async () => few) });

    await open(api);
    await tick(10);

    const row = screen.getByText("pandas", { selector: "b" }).closest(".skillrow")!;
    expect(row.querySelector(".bar-fill")).toBeNull();
    expect(row).toHaveTextContent("1 sur 1");
  });

  it("goes from the last question to the result", async () => {
    const api = fakeApi({ nextQuestion: vi.fn().mockResolvedValueOnce(asked(1)).mockResolvedValueOnce(finished) });
    await open(api);
    await click(fr.quiz.start);

    await click(/un/);
    await tick(100);

    expect(api.getResult).toHaveBeenCalledWith("q-1");
    expect(screen.getByText("1 sur 2")).toBeInTheDocument();
  });

  it.each([
    ["no_skill", fr.quiz.failedNoSkill],
    ["nothing_prepared", fr.quiz.failedNothing],
  ])("says why a quiz could not be made: %s", async (failure, words) => {
    await open(fakeApi({ getQuiz: vi.fn(async () => state({ status: "failed", failure: failure as QuizState["failure"] })) }));

    expect(screen.getByRole("alert")).toHaveTextContent(words);
  });

  it("says a quiz that no longer exists, and offers the way home", async () => {
    await open(fakeApi({ getQuiz: vi.fn().mockRejectedValue(new ApiError(404, "quiz_not_found", "x")) }));

    expect(screen.getByRole("alert")).toHaveTextContent(fr.errors.quiz_not_found);
    expect(screen.getByRole("link", { name: fr.quiz.home })).toHaveAttribute("href", "/fr");
  });
});
