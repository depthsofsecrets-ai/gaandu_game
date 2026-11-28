const $ = (selector) => document.querySelector(selector);
const welcome = $("#welcome");
const game = $("#game");
const serverInput = $("#server-url");
const welcomeMessage = $("#welcome-message");
const gameMessage = $("#game-message");
const phaseControls = $("#phase-controls");
const playerList = $("#player-list");
const wheel = $("#wheel");

let apiBase = localStorage.getItem("spin-and-dare-api") || "";
let socket;
let session;
let lastAnimatedRound = 0;

serverInput.value = apiBase;

function showMessage(target, message) {
  target.textContent = message || "";
}

function getApiBase() {
  const value = serverInput.value.trim().replace(/\/+$/, "");
  if (!value) {
    throw new Error("Enter the backend URL from your Render service first.");
  }
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error("Enter a valid server URL, including https://.");
  }
  if (url.protocol !== "https:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
    throw new Error("Use an https:// URL for the deployed game server.");
  }
  localStorage.setItem("spin-and-dare-api", value);
  return value;
}

async function requestJson(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error("Could not reach the game server. Check the URL and try again.");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.error || "The server could not complete that request.");
  }
  return body;
}

async function enterRoom(roomCode, playerId, serverUrl) {
  session = { roomCode, playerId, serverUrl };
  $("#room-code-label").textContent = roomCode;
  welcome.classList.add("hidden");
  game.classList.remove("hidden");
  showMessage(gameMessage, "");

  const wsUrl = new URL(serverUrl);
  wsUrl.protocol = wsUrl.protocol === "https:" ? "wss:" : "ws:";
  wsUrl.pathname = `/ws/${encodeURIComponent(roomCode)}/${encodeURIComponent(playerId)}`;
  socket = new WebSocket(wsUrl);
  socket.addEventListener("message", (event) => {
    let message;
    try {
      message = JSON.parse(event.data);
    } catch {
      showMessage(gameMessage, "Received an invalid update from the server.");
      return;
    }
    if (message.type === "state") renderState(message);
    if (message.type === "error") showMessage(gameMessage, message.message);
  });
  socket.addEventListener("close", () => {
    if (session?.playerId === playerId) {
      showMessage(gameMessage, "Disconnected from the room. Refresh and rejoin to continue.");
    }
  });
  socket.addEventListener("error", () => {
    showMessage(gameMessage, "Could not connect to the room. Check your server URL and try again.");
  });
}

function sendAction(action) {
  if (!socket || socket.readyState !== WebSocket.OPEN) {
    showMessage(gameMessage, "Connecting to the room. Try again in a moment.");
    return;
  }
  socket.send(JSON.stringify(action));
  showMessage(gameMessage, "");
}

function addButton(label, action, className = "button button-primary") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.addEventListener("click", action);
  phaseControls.append(button);
  return button;
}

function addDareForm() {
  const form = document.createElement("form");
  form.className = "phase-controls";
  const label = document.createElement("label");
  label.className = "field";
  const caption = document.createElement("span");
  caption.textContent = "Your dare (keep it safe and respectful)";
  const input = document.createElement("textarea");
  input.className = "field-input";
  input.maxLength = 240;
  input.required = true;
  input.placeholder = "Suggest something fun...";
  input.setAttribute("aria-label", "Your dare");
  label.append(caption, input);
  const submit = document.createElement("button");
  submit.type = "submit";
  submit.className = "button button-primary";
  submit.textContent = "Submit dare";
  form.append(label, submit);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendAction({ type: "submit_dare", dare: input.value });
  });
  phaseControls.append(form);
}

function renderState(state) {
  const me = state.players.find((player) => player.id === session.playerId);
  const gandu = state.players.find((player) => player.id === state.gandu_id);
  $("#player-count").textContent = state.players.length;
  $("#dare-count").textContent = `${state.dare_count} ${state.dare_count === 1 ? "dare" : "dares"} in`;
  $("#round-label").textContent = `ROUND ${Math.max(1, state.round_number)}`;
  $("#room-code-label").textContent = state.room_code;

  playerList.replaceChildren();
  for (const player of state.players) {
    const item = document.createElement("li");
    item.className = "player-row";
    const avatar = document.createElement("span");
    avatar.className = "avatar";
    avatar.textContent = player.name.trim().charAt(0).toUpperCase();
    const name = document.createElement("span");
    name.className = "player-name";
    name.textContent = player.name + (player.id === session.playerId ? " (you)" : "");
    item.append(avatar, name);
    if (player.is_host) {
      const badge = document.createElement("span");
      badge.className = "role-badge";
      badge.textContent = "host";
      item.append(badge);
    }
    if (player.id === state.gandu_id) {
      const badge = document.createElement("span");
      badge.className = "role-badge selected";
      badge.textContent = "picked";
      item.append(badge);
    }
    playerList.append(item);
  }

  const banner = $("#gandu-banner");
  banner.classList.toggle("hidden", !gandu);
  banner.textContent = gandu ? `${gandu.name} is in the spotlight this round` : "";
  phaseControls.replaceChildren();

  if (state.round_number > lastAnimatedRound) {
    lastAnimatedRound = state.round_number;
    wheel.classList.remove("spinning");
    void wheel.offsetWidth;
    wheel.classList.add("spinning");
    window.setTimeout(() => wheel.classList.remove("spinning"), 2500);
  }

  const title = $("#phase-title");
  const copy = $("#phase-copy");
  if (state.phase === "lobby") {
    title.textContent = "Ready for another spin?";
    copy.textContent = state.players.length < 2
      ? "Share the code and wait for at least one more player."
      : "The host can spin when everyone is ready.";
    if (me?.is_host && state.players.length >= 2) {
      addButton("Spin the wheel", () => sendAction({ type: "start_round" }));
    }
  } else if (state.phase === "submitting") {
    title.textContent = "Send in a dare";
    copy.textContent = me?.id === state.gandu_id
      ? "Your friends are choosing a dare for you. Hang tight!"
      : "Everyone except the selected player can submit one dare. The host draws when ready.";
    if (me?.id !== state.gandu_id && !state.my_dare_submitted) addDareForm();
    if (me?.is_host) {
      const draw = document.createElement("button");
      draw.type = "button";
      draw.className = "button button-primary";
      draw.textContent = state.dare_count ? "Draw a random dare" : "Waiting for a dare";
      draw.disabled = state.dare_count === 0;
      draw.addEventListener("click", () => sendAction({ type: "select_dare" }));
      phaseControls.append(draw);
    }
    if (state.my_dare_submitted) {
      const submitted = document.createElement("p");
      submitted.className = "phase-copy";
      submitted.textContent = "Your dare is in. You can change it by submitting again.";
      phaseControls.append(submitted);
    }
  } else if (state.phase === "performing") {
    title.textContent = me?.id === state.gandu_id ? "Your dare is up!" : "The dare is in!";
    copy.textContent = me?.id === state.gandu_id
      ? "If you are comfortable with it, give it a go. You can always pass."
      : "The selected player can mark it done when they are ready.";
    const dare = document.createElement("p");
    dare.className = "gandu-banner";
    dare.textContent = state.selected_dare || "No dare selected";
    phaseControls.append(dare);
    if (me?.id === state.gandu_id) {
      addButton("I did the dare", () => sendAction({ type: "mark_done" }));
      const pass = document.createElement("p");
      pass.className = "phase-copy";
      pass.textContent = "Need to pass? Leave the room or talk with your group; no one should be pressured.";
      phaseControls.append(pass);
    }
  } else if (state.phase === "approval") {
    title.textContent = me?.id === state.gandu_id ? "Waiting for the crew" : "Did they do it?";
    copy.textContent = me?.id === state.gandu_id
      ? "The next round starts after everyone else approves."
      : "If they completed the dare, approve to move on to the next round.";
    const dare = document.createElement("p");
    dare.className = "gandu-banner";
    dare.textContent = state.selected_dare || "Dare completed";
    phaseControls.append(dare);
    if (me?.id !== state.gandu_id) {
      const approvalButton = addButton(
        state.my_approved ? "Approved" : `Approve (${state.approved_count}/${state.approval_count})`,
        () => sendAction({ type: "approve" }),
        "button button-primary",
      );
      approvalButton.disabled = state.my_approved;
    } else {
      const waiting = document.createElement("p");
      waiting.className = "phase-copy";
      waiting.textContent = `${state.approved_count} of ${state.approval_count} players have approved.`;
      phaseControls.append(waiting);
    }
  }
}

$("#create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showMessage(welcomeMessage, "");
  try {
    const serverUrl = getApiBase();
    const result = await requestJson(`${serverUrl}/api/rooms`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("#host-name").value }),
    });
    await enterRoom(result.room_code, result.player_id, serverUrl);
  } catch (error) {
    showMessage(welcomeMessage, error.message);
  }
});

$("#join-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  showMessage(welcomeMessage, "");
  try {
    const serverUrl = getApiBase();
    const code = $("#room-code-input").value.trim().toUpperCase();
    const result = await requestJson(`${serverUrl}/api/rooms/${encodeURIComponent(code)}/join`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("#join-name").value }),
    });
    await enterRoom(result.room_code, result.player_id, serverUrl);
  } catch (error) {
    showMessage(welcomeMessage, error.message);
  }
});

$("#copy-code").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("#room-code-label").textContent);
    $("#copy-code").textContent = "Code copied!";
  } catch {
    showMessage(gameMessage, "Could not copy automatically. Share the room code shown above.");
  }
});

$("#leave-room").addEventListener("click", () => {
  if (socket) socket.close();
  socket = null;
  session = null;
  game.classList.add("hidden");
  welcome.classList.remove("hidden");
  showMessage(welcomeMessage, "");
});
