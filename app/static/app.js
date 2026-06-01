const dashboardUrl = "/api/dashboard";
const weeklyStorageKey = "study-orbit-weekly-plan";
const uiStateStorageKey = "study-orbit-ui-state";
const timerStateStorageKey = "study-orbit-timer-state";

const els = {
  dailySummary: document.getElementById("dailySummary"),
  dueReviewCount: document.getElementById("dueReviewCount"),
  sessionCountText: document.getElementById("sessionCountText"),
  minutesThisWeek: document.getElementById("minutesThisWeek"),
  physicsThisWeek: document.getElementById("physicsThisWeek"),
  linearThisWeek: document.getElementById("linearThisWeek"),
  physicsProgressText: document.getElementById("physicsProgressText"),
  linearProgressText: document.getElementById("linearProgressText"),
  decisionHeadline: document.getElementById("decisionHeadline"),
  decisionCardTitle: document.getElementById("decisionCardTitle"),
  decisionCardText: document.getElementById("decisionCardText"),
  todayPlan: document.getElementById("todayPlan"),
  reviewList: document.getElementById("reviewList"),
  recentSessions: document.getElementById("recentSessions"),
  questionList: document.getElementById("questionList"),
  selectedBlockCard: document.getElementById("selectedBlockCard"),
  timerDisplay: document.getElementById("timerDisplay"),
  timerStatus: document.getElementById("timerStatus"),
  timerPhase: document.getElementById("timerPhase"),
  reflectionModal: document.getElementById("reflectionModal"),
};

const appState = {
  textbooks: [],
  schedule: null,
  selectedBlock: null,
  weeklyPlan: loadWeeklyPlan(),
  uiState: loadUiState(),
};

const timerState = {
  intervalId: null,
  secondsLeft: 25 * 60,
  phase: "ready",
  activeSession: null,
  completedFocusMinutes: 25,
  breakMinutes: 5,
  targetEndsAt: null,
};

document.getElementById("startTimerButton").addEventListener("click", startFocusBlock);
document.getElementById("finishEarlyButton").addEventListener("click", () => finishFocusBlock("ended early"));
document.getElementById("resetTimerButton").addEventListener("click", resetTimer);
document.getElementById("reflectionForm").addEventListener("submit", saveReflection);
document.getElementById("skipReflectionButton").addEventListener("click", closeReflectionModal);
document.getElementById("refreshScheduleButton").addEventListener("click", loadSchedule);
document.getElementById("generateQuizButton").addEventListener("click", generateQuizForSelectedBlock);
document.getElementById("weeklyForm").addEventListener("submit", saveWeeklyPlan);

document.querySelectorAll(".preset").forEach((button) => {
  button.addEventListener("click", () => {
    document.querySelectorAll(".preset").forEach((item) => item.classList.remove("active"));
    button.classList.add("active");
    document.getElementById("focusMinutes").value = button.dataset.focus;
    document.getElementById("breakMinutes").value = button.dataset.break;
    timerState.secondsLeft = Number(button.dataset.focus) * 60;
    persistUiState();
    renderTimer();
    loadSchedule();
  });
});

document.getElementById("focusMinutes").addEventListener("change", () => {
  if (timerState.phase === "ready") {
    timerState.secondsLeft = Number(document.getElementById("focusMinutes").value) * 60;
    renderTimer();
  }
  persistUiState();
  loadSchedule();
});

document.getElementById("breakMinutes").addEventListener("change", () => {
  persistUiState();
  loadSchedule();
});

function loadWeeklyPlan() {
  try {
    return JSON.parse(localStorage.getItem(weeklyStorageKey)) || {
      physicsGoal: "",
      physicsHours: 6,
      physicsCompletion: 0,
      linearGoal: "",
      linearHours: 6,
      linearCompletion: 0,
    };
  } catch {
    return {
      physicsGoal: "",
      physicsHours: 6,
      physicsCompletion: 0,
      linearGoal: "",
      linearHours: 6,
      linearCompletion: 0,
    };
  }
}

function loadUiState() {
  try {
    return JSON.parse(localStorage.getItem(uiStateStorageKey)) || {
      focusMinutes: 25,
      breakMinutes: 5,
      selectedBlock: null,
    };
  } catch {
    return {
      focusMinutes: 25,
      breakMinutes: 5,
      selectedBlock: null,
    };
  }
}

function persistUiState() {
  appState.uiState = {
    focusMinutes: Number(document.getElementById("focusMinutes").value) || 25,
    breakMinutes: Number(document.getElementById("breakMinutes").value) || 5,
    selectedBlock: appState.selectedBlock
      ? {
          subject: appState.selectedBlock.subject,
          chapter: appState.selectedBlock.chapter,
        }
      : null,
  };
  localStorage.setItem(uiStateStorageKey, JSON.stringify(appState.uiState));
}

function persistTimerState() {
  localStorage.setItem(
    timerStateStorageKey,
    JSON.stringify({
      secondsLeft: timerState.secondsLeft,
      phase: timerState.phase,
      activeSession: timerState.activeSession,
      completedFocusMinutes: timerState.completedFocusMinutes,
      breakMinutes: timerState.breakMinutes,
      targetEndsAt: timerState.targetEndsAt,
    }),
  );
}

function clearTimerState() {
  localStorage.removeItem(timerStateStorageKey);
}

function restoreTimerState() {
  try {
    const saved = JSON.parse(localStorage.getItem(timerStateStorageKey));
    if (!saved || !saved.phase || !saved.targetEndsAt) {
      return;
    }

    const remainingSeconds = Math.max(0, Math.ceil((new Date(saved.targetEndsAt).getTime() - Date.now()) / 1000));
    if (saved.phase === "ready") {
      clearTimerState();
      return;
    }

    timerState.phase = saved.phase;
    timerState.activeSession = saved.activeSession ?? null;
    timerState.completedFocusMinutes = Number(saved.completedFocusMinutes) || 25;
    timerState.breakMinutes = Number(saved.breakMinutes) || 5;
    timerState.targetEndsAt = saved.targetEndsAt;
    timerState.secondsLeft = remainingSeconds;

    if (saved.phase === "focus" || saved.phase === "break") {
      timerState.intervalId = window.setInterval(tickTimer, 1000);
    }
  } catch {
    clearTimerState();
  }
}

function fillWeeklyPlanForm() {
  document.getElementById("physicsWeeklyGoal").value = appState.weeklyPlan.physicsGoal || "";
  document.getElementById("physicsWeeklyHours").value = appState.weeklyPlan.physicsHours ?? 6;
  document.getElementById("physicsWeeklyCompletion").value = appState.weeklyPlan.physicsCompletion ?? 0;
  document.getElementById("linearWeeklyGoal").value = appState.weeklyPlan.linearGoal || "";
  document.getElementById("linearWeeklyHours").value = appState.weeklyPlan.linearHours ?? 6;
  document.getElementById("linearWeeklyCompletion").value = appState.weeklyPlan.linearCompletion ?? 0;
}

function saveWeeklyPlan(event) {
  event.preventDefault();
  appState.weeklyPlan = {
    physicsGoal: document.getElementById("physicsWeeklyGoal").value.trim(),
    physicsHours: Number(document.getElementById("physicsWeeklyHours").value),
    physicsCompletion: Number(document.getElementById("physicsWeeklyCompletion").value),
    linearGoal: document.getElementById("linearWeeklyGoal").value.trim(),
    linearHours: Number(document.getElementById("linearWeeklyHours").value),
    linearCompletion: Number(document.getElementById("linearWeeklyCompletion").value),
  };
  localStorage.setItem(weeklyStorageKey, JSON.stringify(appState.weeklyPlan));
  renderWeeklyStatus({ physics: 0, linear_algebra: 0, total: 0, sessionCount: 0 });
}

function getSelectedIntervals() {
  return {
    focus: Number(document.getElementById("focusMinutes").value),
    breakTime: Number(document.getElementById("breakMinutes").value),
  };
}

function setSelectedBlock(block) {
  appState.selectedBlock = block;
  persistUiState();
  els.selectedBlockCard.innerHTML = `
    <span class="subject-pill ${block.subject}">${block.subject.replace("_", " ")}</span>
    <strong>${block.chapter}</strong>
    <p>${block.goal}</p>
    <p class="muted">${block.review_topics?.length ? `Review: ${block.review_topics.join(", ")}` : "No due review topics attached to this block."}</p>
  `;
  els.timerStatus.textContent = `Ready for ${block.chapter}.`;
}

function restoreSelectedBlock(schedule) {
  const savedBlock = appState.uiState.selectedBlock;
  const blocks = schedule.days[0]?.blocks || [];
  if (!savedBlock || !blocks.length) {
    return false;
  }

  const match = blocks.find((block) => block.subject === savedBlock.subject && block.chapter === savedBlock.chapter);
  if (!match) {
    return false;
  }

  setSelectedBlock(match);
  return true;
}

function startFocusBlock() {
  if (timerState.intervalId || !appState.selectedBlock) {
    if (!appState.selectedBlock) {
      alert("Choose a study block first.");
    }
    return;
  }

  const { focus, breakTime } = getSelectedIntervals();
  timerState.activeSession = {
    session_date: new Date().toISOString().slice(0, 10),
    subject: appState.selectedBlock.subject,
    chapter: appState.selectedBlock.chapter,
    subchapter: "",
    topic: appState.selectedBlock.chapter,
  };
  timerState.completedFocusMinutes = focus;
  timerState.breakMinutes = breakTime;
  timerState.secondsLeft = focus * 60;
  timerState.phase = "focus";
  timerState.targetEndsAt = new Date(Date.now() + focus * 60 * 1000).toISOString();
  els.timerStatus.textContent = `Focusing on ${appState.selectedBlock.chapter}.`;
  persistTimerState();
  renderTimer();
  timerState.intervalId = window.setInterval(tickTimer, 1000);
}

function tickTimer() {
  if (timerState.targetEndsAt) {
    timerState.secondsLeft = Math.max(0, Math.ceil((new Date(timerState.targetEndsAt).getTime() - Date.now()) / 1000));
  }

  if (timerState.secondsLeft > 0) {
    renderTimer();
    return;
  }

  if (timerState.phase === "focus") {
    finishFocusBlock("completed");
    return;
  }

  clearInterval(timerState.intervalId);
  timerState.intervalId = null;
  timerState.phase = "ready";
  timerState.targetEndsAt = null;
  timerState.secondsLeft = getSelectedIntervals().focus * 60;
  els.timerStatus.textContent = "Break finished. Ready for the next block.";
  clearTimerState();
  renderTimer();
}

function finishFocusBlock(reason) {
  if (timerState.phase !== "focus") {
    return;
  }

  clearInterval(timerState.intervalId);
  timerState.intervalId = null;
  timerState.phase = "break";
  timerState.secondsLeft = timerState.breakMinutes * 60;
  timerState.targetEndsAt = new Date(Date.now() + timerState.breakMinutes * 60 * 1000).toISOString();
  els.timerStatus.textContent = `Focus block ${reason}. Break started.`;
  persistTimerState();
  renderTimer();
  openReflectionModal();
  timerState.intervalId = window.setInterval(tickTimer, 1000);
}

function resetTimer() {
  clearInterval(timerState.intervalId);
  timerState.intervalId = null;
  timerState.phase = "ready";
  timerState.activeSession = null;
  timerState.targetEndsAt = null;
  timerState.secondsLeft = getSelectedIntervals().focus * 60;
  els.timerStatus.textContent = appState.selectedBlock
    ? `Ready for ${appState.selectedBlock.chapter}.`
    : "Choose a chapter block to begin.";
  clearTimerState();
  renderTimer();
}

function openReflectionModal() {
  document.getElementById("reflectionForm").reset();
  document.getElementById("reflectionScore").value = "70";
  els.reflectionModal.classList.remove("hidden");
  els.reflectionModal.setAttribute("aria-hidden", "false");
}

function closeReflectionModal() {
  els.reflectionModal.classList.add("hidden");
  els.reflectionModal.setAttribute("aria-hidden", "true");
}

async function saveReflection(event) {
  event.preventDefault();
  if (!timerState.activeSession) {
    closeReflectionModal();
    return;
  }

  const wrongTopics = document.getElementById("reflectionStruggles").value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);

  await postJson("/api/sessions", {
    session_date: timerState.activeSession.session_date,
    subject: timerState.activeSession.subject,
    topic: timerState.activeSession.topic,
    chapter: timerState.activeSession.chapter,
    subchapter: "",
    session_type: document.getElementById("reflectionType").value,
    duration_minutes: timerState.completedFocusMinutes,
    score: Number(document.getElementById("reflectionScore").value),
    wrong_topics: wrongTopics,
    learned: document.getElementById("reflectionLearned").value.trim(),
    review_requested: document.getElementById("reflectionReview").checked,
    notes: document.getElementById("reflectionNotes").value.trim(),
  });

  closeReflectionModal();
  timerState.activeSession = null;
  if (timerState.phase === "ready") {
    clearTimerState();
  } else {
    persistTimerState();
  }
  await loadDashboard();
  await loadSchedule();
}

async function generateQuizForSelectedBlock() {
  if (!appState.selectedBlock) {
    alert("Choose a study block first.");
    return;
  }

  const matchingBook = appState.textbooks.find((book) => book.subject === appState.selectedBlock.subject);
  if (!matchingBook) {
    return;
  }

  const data = await postJson("/api/questions/generate", {
    textbook_id: Number(matchingBook.id),
    topic: appState.selectedBlock.chapter,
    count: 4,
  });
  renderQuestions(data.questions);
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse(response);
}

async function handleResponse(response) {
  const data = await response.json();
  if (!response.ok) {
    alert(data.detail || "Something went wrong.");
    throw new Error(data.detail || "Request failed");
  }
  return data;
}

function renderTimer() {
  const minutes = Math.floor(timerState.secondsLeft / 60);
  const seconds = timerState.secondsLeft % 60;
  els.timerDisplay.textContent = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  els.timerPhase.textContent =
    timerState.phase === "focus" ? "Focus" : timerState.phase === "break" ? "Break" : "Ready";
}

function renderQuestions(questions) {
  els.questionList.innerHTML = "";
  questions.forEach((item) => {
    const card = document.createElement("article");
    card.className = "session-item";
    card.innerHTML = `
      <p class="small-label">${item.topic}</p>
      <strong>${item.question}</strong>
      <p class="muted">${item.answer}</p>
    `;
    els.questionList.appendChild(card);
  });
}

function renderWeeklyStatus(stats) {
  const physicsTargetMinutes = Number(appState.weeklyPlan.physicsHours || 0) * 60;
  const linearTargetMinutes = Number(appState.weeklyPlan.linearHours || 0) * 60;

  document.getElementById("physicsWeeklyStatus").textContent =
    `${stats.physics} of ${physicsTargetMinutes} target minutes reached`;
  document.getElementById("linearWeeklyStatus").textContent =
    `${stats.linear_algebra} of ${linearTargetMinutes} target minutes reached`;

  els.minutesThisWeek.textContent = `${stats.total} min`;
  els.physicsThisWeek.textContent = `${stats.physics} min`;
  els.linearThisWeek.textContent = `${stats.linear_algebra} min`;
  els.sessionCountText.textContent = `${stats.sessionCount} sessions logged`;

  const physicsPercent = physicsTargetMinutes ? Math.round((stats.physics / physicsTargetMinutes) * 100) : 0;
  const linearPercent = linearTargetMinutes ? Math.round((stats.linear_algebra / linearTargetMinutes) * 100) : 0;

  els.physicsProgressText.textContent = `${physicsPercent}% of target reached`;
  els.linearProgressText.textContent = `${linearPercent}% of target reached`;

  const needsPhysics = stats.physics < stats.linear_algebra;
  const cueTitle = needsPhysics ? "Physics needs attention" : "Linear algebra needs attention";
  const cueText = needsPhysics
    ? "Physics is under the current weekly pace, so the next block should probably go there."
    : "Linear algebra is under the current weekly pace, so the next block should probably go there.";

  els.decisionHeadline.textContent = cueTitle;
  els.decisionCardTitle.textContent = needsPhysics ? "Physics needs attention" : "Linear needs attention";
  els.decisionCardText.textContent = cueText;
}

function renderReviews(reviewData) {
  els.reviewList.innerHTML = "";
  els.dueReviewCount.textContent = String(reviewData.count);
  els.dailySummary.textContent = reviewData.summary || "No overdue reviews today.";

  if (!reviewData.items.length) {
    els.reviewList.innerHTML = '<p class="muted">Nothing due right now.</p>';
    return;
  }

  reviewData.items.slice(0, 6).forEach((item) => {
    const card = document.createElement("article");
    card.className = "session-item";
    card.innerHTML = `
      <p class="small-label">${item.subject.replace("_", " ")}</p>
      <strong>${item.topic}</strong>
      <button class="ghost-button small-button">Mark reviewed</button>
    `;
    card.querySelector("button").addEventListener("click", async () => {
      await postJson(`/api/review/${item.id}/complete`, { quality: 4 });
      await loadDashboard();
      await loadSchedule();
    });
    els.reviewList.appendChild(card);
  });
}

function renderRecentSessions(sessions) {
  els.recentSessions.innerHTML = "";
  if (!sessions.length) {
    els.recentSessions.innerHTML = '<p class="muted">No study sessions logged yet.</p>';
    return;
  }

  sessions.slice(0, 6).forEach((session) => {
    const wrongTopics = JSON.parse(session.wrong_topics_json || "[]");
    const card = document.createElement("article");
    card.className = "session-item";
    card.innerHTML = `
      <p class="small-label">${session.subject.replace("_", " ")}</p>
      <strong>${session.chapter || session.topic}</strong>
      <p class="muted">${session.duration_minutes} min • score ${session.score}</p>
      <p>${session.learned || session.notes || ""}</p>
      <p class="muted">${wrongTopics.length ? `Watch: ${wrongTopics.join(", ")}` : ""}</p>
    `;
    els.recentSessions.appendChild(card);
  });
}

function renderTodayPlan(schedule) {
  els.todayPlan.innerHTML = "";
  const blocks = schedule.days[0]?.blocks || [];
  if (!blocks.length) {
    els.todayPlan.innerHTML = '<p class="muted">No study blocks ready yet.</p>';
    return;
  }

  blocks.forEach((block, index) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "plan-card";
    if (appState.selectedBlock && appState.selectedBlock.subject === block.subject && appState.selectedBlock.chapter === block.chapter) {
      card.classList.add("selected");
    }
    card.innerHTML = `
      <p class="small-label">${block.subject.replace("_", " ")}</p>
      <strong>${block.chapter}</strong>
      <p class="muted">${block.goal}</p>
      <p class="muted">${block.pomodoros} pomodoro block${block.pomodoros > 1 ? "s" : ""} of ${block.focus_minutes}/${block.break_minutes}</p>
    `;
    card.addEventListener("click", () => {
      setSelectedBlock(block);
      renderTodayPlan(schedule);
    });
    if (!appState.selectedBlock && index === 0) {
      setSelectedBlock(block);
      card.classList.add("selected");
    }
    els.todayPlan.appendChild(card);
  });
}

async function loadDashboard() {
  const dashboard = await fetch(dashboardUrl).then(handleResponse);
  const reviewData = await fetch("/api/review/today").then(handleResponse);

  appState.textbooks = dashboard.textbooks || [];
  renderReviews(reviewData);
  renderRecentSessions(dashboard.recent_sessions);

  const subjectTotals = dashboard.subject_totals || [];
  const stats = {
    physics: 0,
    linear_algebra: 0,
    total: 0,
    sessionCount: 0,
  };

  subjectTotals.forEach((row) => {
    stats[row.subject] = row.total_minutes;
    stats.total += row.total_minutes;
    stats.sessionCount += row.session_count;
  });

  renderWeeklyStatus(stats);
}

async function loadSchedule() {
  const schedule = await postJson("/api/schedule", {
    focus_minutes: Number(document.getElementById("focusMinutes").value),
    break_minutes: Number(document.getElementById("breakMinutes").value),
    days: 7,
  });
  appState.schedule = schedule;
  if (!restoreSelectedBlock(schedule)) {
    appState.selectedBlock = null;
  }
  renderTodayPlan(schedule);
}

document.getElementById("focusMinutes").value = String(appState.uiState.focusMinutes || 25);
document.getElementById("breakMinutes").value = String(appState.uiState.breakMinutes || 5);
timerState.secondsLeft = Number(document.getElementById("focusMinutes").value) * 60;
restoreTimerState();
fillWeeklyPlanForm();
renderTimer();
loadDashboard();
loadSchedule();
