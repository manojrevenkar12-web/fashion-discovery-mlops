import { fireEvent, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

// The committed export of the study (fdm export), so the dashboard is tested against the real data shape.
const results = JSON.parse(readFileSync("public/data/results.json", "utf8"));

function serve(body: unknown, status = 200) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) =>
    url.endsWith("results.json") && body !== null ? new Response(JSON.stringify(body), { status }) : new Response("", { status: 404 })));
}

afterEach(() => vi.unstubAllGlobals());

describe("dashboard", () => {
  it("opens on catalogue freshness with the study's numbers", async () => {
    serve(results);
    render(<App />);
    expect(await screen.findByText("A catalogue that changes every hour")).toBeTruthy();
    expect(screen.getAllByText("Streaming, size-aware").length).toBeGreaterThan(0);
    expect(screen.getByRole("img", { name: /Value per 1,000 sessions/ })).toBeTruthy();
  });

  it("shows the release ladder with a stage that stops each wrong model", async () => {
    serve(results);
    render(<App />);
    await screen.findByText("A catalogue that changes every hour");
    fireEvent.click(screen.getByRole("button", { name: /Model releases/ }));
    expect(await screen.findByText("Every model change climbs the same ladder")).toBeTruthy();
    expect(screen.getAllByText("Stop").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Release ladder")).toBeTruthy();
  });

  it("shows the peak and the incident, then the serving view", async () => {
    serve(results);
    render(<App />);
    await screen.findByText("A catalogue that changes every hour");
    fireEvent.click(screen.getByRole("button", { name: /Peak and incidents/ }));
    expect(await screen.findByText("Through the peak, minute by minute")).toBeTruthy();
    expect(screen.getByText(/crash-loops during a limited drop/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Serving/ }));
    expect(await screen.findByText("The serving path, measured")).toBeTruthy();
  });

  it("has empty and error states with retry", async () => {
    serve(null);
    const { unmount } = render(<App />);
    expect(await screen.findByText("No results yet")).toBeTruthy();
    unmount();
    serve(results, 500);
    render(<App />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
