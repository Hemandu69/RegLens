import { connection } from "next/server";
import { cache } from "react";

import { api, ApiError } from "@/lib/api";
import type { SharedAnswer } from "@/lib/types";

const TOKEN = /^[A-Za-z0-9_-]{8,40}$/;

/** One shared answer; `count` adds a view (the page does, link previews don't). */
export const getShared = cache(async (token: string, count: boolean): Promise<SharedAnswer | null> => {
  if (!TOKEN.test(token)) return null;
  await connection(); // per request: signing reads the clock, and views count
  try {
    return await api<SharedAnswer>(`/shared/${token}?count=${count}`, { caller: "anonymous" });
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return null;
    throw err;
  }
});
