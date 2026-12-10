
const result = document.querySelector("#result");
const history = document.querySelector("#history");
const historyRows = document.querySelector("#history-rows");
const historySummary = document.querySelector("#history-summary");

const loginButton = document.querySelector("#login");
const logoutButton = document.querySelector("#logout");
const sessionStatus = document.querySelector("#session-status");
const protectedControls = document.querySelector("#protected-controls");
const adminControls = document.querySelector("#admin-controls");

const config = window.ARTECO_CONFIG || {};
const apiUrl = String(config.api_url || "").replace(/\/+$/, "");
const cognitoDomain = String(config.cognito_domain || "").replace(/\/+$/, "");
const clientId = config.cognito_client_id;
const redirectUri = window.location.origin + "/";

let accessToken = null;
let expiresAt = 0;
let expirationTimer = null;

function base64Url(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

function randomValue() {
  return base64Url(
    crypto.getRandomValues(new Uint8Array(32))
  );
}

function sessionClaims(token) {
  if (!token) return {};

  try {
    const parts = token.split(".");
    if (parts.length !== 3) return {};

    const encoded = parts[1]
      .replace(/-/g, "+")
      .replace(/_/g, "/");

    const padded = encoded.padEnd(
      Math.ceil(encoded.length / 4) * 4, "="
    );

    const bytes = Uint8Array.from(
      atob(padded), char => char.charCodeAt(0)
    );

    const claims = JSON.parse(
      new TextDecoder().decode(bytes)
    );

    return claims.token_use === "access" ? claims : {};
  } catch {
    return {};
  }
}

function sessionGroups(token) {
  const groups = sessionClaims(token)["cognito:groups"];
  return Array.isArray(groups) ? groups : [];
}

function setSession(token = null, expiresIn = 0) {
  clearTimeout(expirationTimer);

  accessToken = token;
  expiresAt = token ? Date.now() + expiresIn * 1000 : 0;

  const groups = sessionGroups(token);
  const isAdmin = groups.includes("administradores");
  const isOperator = groups.includes("operadores");
  const hasAccess = Boolean(token) && (isAdmin || isOperator);

  protectedControls.disabled = !hasAccess;
  protectedControls.hidden = !hasAccess;

  adminControls.disabled = !isAdmin;
  adminControls.hidden = !isAdmin;
  loginButton.hidden = Boolean(token);
  logoutButton.hidden = !token;

  if (!token) {
    sessionStatus.textContent = "Inicie sesión para acceder al sistema.";
  } else if (isAdmin) {
    sessionStatus.textContent = "Sesión autenticada: Administrador.";
  } else if (isOperator) {
    sessionStatus.textContent = "Sesión autenticada: Operador.";
  } else {
    sessionStatus.textContent = "Usuario sin permisos asignados.";
  }

  if (token) {
    expirationTimer = setTimeout(() => {
      setSession();
      result.textContent = "La sesión expiró. Inicie sesión nuevamente.";
    }, expiresIn * 1000);
  } else {
    history.hidden = true;
    historyRows.replaceChildren();
    historySummary.textContent = "";
    document.querySelector("#vehicle-form").reset();
    document.querySelector("#vehicle-status-form").reset();
    document.querySelector("#access-form").reset();
    document.querySelector("#history-plate").value = "";
    result.textContent = "";
  }
}

async function login() {
  loginButton.disabled = true;

  const verifier = randomValue();
  const state = randomValue();

  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(verifier)
  );

  sessionStorage.setItem(
    "arteco_oauth_transaction",
    JSON.stringify({ verifier, state })
  );

  const params = new URLSearchParams({
    response_type: "code",
    client_id: clientId,
    redirect_uri: redirectUri,
    scope: "openid email",
    state,
    code_challenge_method: "S256",
    code_challenge: base64Url(new Uint8Array(digest))
  });

  window.location.assign(
    cognitoDomain + "/oauth2/authorize?" + params.toString()
  );
}

async function handleCallback() {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("code");
  const oauthError = params.get("error");

  if (!code && !oauthError) return;

  const stored = sessionStorage.getItem(
    "arteco_oauth_transaction"
  );

  sessionStorage.removeItem("arteco_oauth_transaction");

  window.history.replaceState({}, "", redirectUri);

  if (!stored) {
    throw new Error("Solicitud de autenticación no reconocida.");
  }

  const transaction = JSON.parse(stored);

  if (params.get("state") !== transaction.state) {
    throw new Error("Estado de autenticación inválido.");
  }

  if (oauthError) {
    throw new Error("Cognito no pudo completar la autenticación.");
  }

  const response = await fetch(
    cognitoDomain + "/oauth2/token",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded"
      },
      body: new URLSearchParams({
        grant_type: "authorization_code",
        client_id: clientId,
        code,
        redirect_uri: redirectUri,
        code_verifier: transaction.verifier
      }),
      cache: "no-store",
      redirect: "error"
    }
  );

  if (!response.ok) {
    throw new Error("No fue posible establecer la sesión.");
  }

  const tokens = await response.json();
  const expiresIn = Number(tokens.expires_in);

  if (!tokens.access_token ||
      !Number.isFinite(expiresIn) ||
      expiresIn <= 0) {
    throw new Error("Respuesta de autenticación inválida.");
  }

  setSession(tokens.access_token, expiresIn);
}

function logout() {
  setSession();
  sessionStorage.removeItem("arteco_oauth_transaction");

  const params = new URLSearchParams({
    client_id: clientId,
    logout_uri: redirectUri
  });

  window.location.assign(
    cognitoDomain + "/logout?" + params.toString()
  );
}

async function callApi(method, payload, query = "") {
  if (!accessToken || Date.now() >= expiresAt) {
    setSession();
    throw new Error("Debe iniciar sesión nuevamente.");
  }

  const requestToken = accessToken;

  result.textContent = "Procesando...";

  const headers = {
    Authorization: "Bearer " + requestToken
  };

  if (payload) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(
    apiUrl + "/vehicle-access" + query,
    {
      method,
      headers,
      body: payload ? JSON.stringify(payload) : undefined,
      cache: "no-store",
      redirect: "error"
    }
  );

  if (requestToken !== accessToken) {
    throw new Error("La sesión ha cambiado.");
  }

  if (response.status === 401) {
    setSession();
    throw new Error("Sesión no válida o expirada.");
  }

  if (response.status === 403) {
    throw new Error("No tiene permiso para realizar esta operación.");
  }

  const body = await response.json();

  if (requestToken !== accessToken) {
    throw new Error("La sesi\u00f3n ha cambiado.");
  }

  result.textContent = JSON.stringify(body, null, 2);

  if (!response.ok) {
    throw new Error(body.error || "Error del API");
  }

  return body;
}

loginButton.addEventListener("click", async () => {
  try {
    await login();
  } catch (error) {
    result.textContent = error.message;
    loginButton.disabled = false;
  }
});

logoutButton.addEventListener("click", logout);

let adminInFlight = false;

async function submitAdminMutation(payload, onSuccess) {
  if (adminInFlight) return;

  const requestToken = accessToken;
  const actor = sessionClaims(requestToken).sub;

  if (!requestToken || !actor || Date.now() >= expiresAt) {
    result.textContent = "Debe iniciar sesi\u00f3n nuevamente.";
    return;
  }

  const buttons = [
    ...document.querySelectorAll(
      "#vehicle-form button, #vehicle-status-form button"
    )
  ];

  adminInFlight = true;
  buttons.forEach(button => button.disabled = true);

  try {
    const canonical = JSON.stringify([
      payload.action,
      payload.plate,
      payload.owner_name || null
    ]);

    const digest = await crypto.subtle.digest(
      "SHA-256",
      new TextEncoder().encode(canonical)
    );

    const key = [
      "arteco_pending_admin",
      apiUrl,
      clientId,
      actor,
      base64Url(new Uint8Array(digest))
    ].join(":");

    if (requestToken !== accessToken) return;

    let requestId = sessionStorage.getItem(key);

    if (!requestId) {
      requestId = crypto.randomUUID();
      sessionStorage.setItem(key, requestId);
    }

    const response = await callApi("POST", {
      ...payload,
      request_id: requestId
    });

    const expectedActive =
      payload.action !== "deactivate_vehicle";

    if (response.plate !== payload.plate ||
        response.active !== expectedActive) {
      throw new Error(
        "No se pudo confirmar la operaci\u00f3n."
      );
    }

    if (payload.action === "register_vehicle" &&
        response.owner_name !== payload.owner_name) {
      throw new Error(
        "No se pudo confirmar el propietario."
      );
    }

    sessionStorage.removeItem(key);

    if (requestToken !== accessToken) return;

    const messages = {
      register_vehicle: "Veh\u00edculo registrado correctamente.",
      deactivate_vehicle: "Veh\u00edculo desactivado correctamente.",
      reactivate_vehicle: "Veh\u00edculo reactivado correctamente."
    };

    result.textContent = messages[payload.action];

    if (onSuccess) onSuccess();

  } catch (error) {
    if (requestToken === accessToken) {
      result.textContent = error.message +
        " Si el resultado es incierto, reintente con los mismos datos.";
    }
  } finally {
    adminInFlight = false;
    buttons.forEach(button => button.disabled = false);
  }
}

document.querySelector("#vehicle-form").addEventListener(
  "submit", async (event) => {
    event.preventDefault();

    if (adminInFlight) return;

    const plateInput = document.querySelector("#vehicle-plate");
    const ownerInput = document.querySelector("#owner-name");

    const originalPlate = plateInput.value;
    const originalOwner = ownerInput.value;

    const plate = originalPlate.toUpperCase()
      .replace(/-/g, "").trim();

    const ownerName = originalOwner.trim();

    if (!/^[A-Z0-9]{5,8}$/.test(plate)) {
      result.textContent = "Ingrese una placa v\u00e1lida.";
      return;
    }

    if (!ownerName || [...ownerName].length > 120) {
      result.textContent =
        "El propietario debe contener entre 1 y 120 caracteres.";
      return;
    }

    await submitAdminMutation({
      action: "register_vehicle",
      plate,
      owner_name: ownerName
    }, () => {
      if (plateInput.value === originalPlate &&
          ownerInput.value === originalOwner) {
        plateInput.value = "";
        ownerInput.value = "";
      }
    });
  }
);

document.querySelector("#vehicle-status-form").addEventListener(
  "submit", async (event) => {
    event.preventDefault();

    if (adminInFlight) return;

    const plateInput = document.querySelector("#status-plate");
    const actionInput = document.querySelector("#status-action");

    const originalPlate = plateInput.value;
    const plate = originalPlate.toUpperCase()
      .replace(/-/g, "").trim();

    const action = actionInput.value;

    if (!/^[A-Z0-9]{5,8}$/.test(plate)) {
      result.textContent = "Ingrese una placa v\u00e1lida.";
      return;
    }

    if (!["deactivate_vehicle", "reactivate_vehicle"].includes(action)) {
      result.textContent = "Operaci\u00f3n inv\u00e1lida.";
      return;
    }

    const operation = action === "deactivate_vehicle"
      ? "desactivar"
      : "reactivar";

    if (!window.confirm(
      `Confirme que desea ${operation} el veh\u00edculo ${plate}.`
    )) {
      return;
    }

    await submitAdminMutation({ action, plate }, () => {
      if (plateInput.value === originalPlate &&
          actionInput.value === action) {
        plateInput.value = "";
      }
    });
  }
);

let accessInFlight = false;

async function pendingAccessKey(payload, actor) {
  const canonical = JSON.stringify([
    payload.plate,
    payload.event_type,
    payload.gate_id
  ]);

  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(canonical)
  );

  return [
    "arteco_pending_access",
    clientId,
    actor,
    base64Url(new Uint8Array(digest))
  ].join(":");
}

document.querySelector("#access-form").addEventListener(
  "submit", async (event) => {
    event.preventDefault();

    if (accessInFlight) return;

    const requestToken = accessToken;
    const actor = sessionClaims(requestToken).sub;
    const submitButton = event.currentTarget.querySelector(
      'button[type="submit"], button'
    );

    const plateInput = document.querySelector("#plate");
    const originalPlate = plateInput.value;

    const payload = {
      action: "record_access",
      plate: originalPlate.toUpperCase().replace(/-/g, "").trim(),
      event_type: document.querySelector("#event-type")
        .value.trim().toUpperCase(),
      gate_id: document.querySelector("#gate-id").value.trim()
    };

    if (!requestToken || !actor || Date.now() >= expiresAt) {
      result.textContent = "Debe iniciar sesi\u00f3n nuevamente.";
      return;
    }

    if (!/^[A-Z0-9]{5,8}$/.test(payload.plate)) {
      result.textContent = "Ingrese una placa v\u00e1lida.";
      return;
    }

    if (!["ENTRY", "EXIT"].includes(payload.event_type)) {
      result.textContent = "Tipo de acceso inv\u00e1lido.";
      return;
    }

    if (!payload.gate_id || payload.gate_id.length > 64) {
      result.textContent = "Identificador de puerta inv\u00e1lido.";
      return;
    }

    accessInFlight = true;
    submitButton.disabled = true;

    try {
      const key = await pendingAccessKey(payload, actor);

      if (requestToken !== accessToken) return;

      let requestId = sessionStorage.getItem(key);

      if (!requestId) {
        requestId = crypto.randomUUID();
        sessionStorage.setItem(key, requestId);
      }

      const response = await callApi("POST", {
        ...payload,
        request_id: requestId
      });

      if (response.persistence_completed !== true ||
          !response.event_id) {
        throw new Error("No se pudo confirmar el registro.");
      }

      sessionStorage.removeItem(key);

      if (requestToken !== accessToken) return;

      if (plateInput.value === originalPlate) {
        plateInput.value = "";
      }

    } catch (error) {
      if (requestToken === accessToken) {
        result.textContent =
          error.message +
          " Si el resultado es incierto, reintente con los mismos datos.";
      }
    } finally {
      accessInFlight = false;
      submitButton.disabled = false;
    }
  }
);

document.querySelector("#refresh-events").addEventListener(
  "click", async () => {
    try {
      const plate = document.querySelector("#history-plate").value.trim();
      const query = plate
        ? "?" + new URLSearchParams({ plate }).toString()
        : "";

      const body = await callApi("GET", undefined, query);

      historyRows.replaceChildren();

      const events = Array.isArray(body.events)
        ? body.events
        : [];

      historySummary.textContent = events.length
        ? `${events.length} accesos encontrados`
        : "No se encontraron accesos.";

      for (const access of events) {
        const row = document.createElement("tr");

        const values = [
          access.occurred_at,
          access.plate,
          access.event_type === "ENTRY" ? "Ingreso" : "Salida",
          access.gate_id,
          access.authorized ? "Autorizado" : "Denegado"
        ];

        for (const value of values) {
          const cell = document.createElement("td");
          cell.textContent = value ?? "";
          row.append(cell);
        }

        historyRows.append(row);
      }

      history.hidden = false;
      result.textContent = "";

    } catch (error) {
      history.hidden = true;
      result.textContent = error.message;
    }
  }
);

async function initialize() {
  try {
    setSession();

    if (!apiUrl || !cognitoDomain || !clientId) {
      throw new Error(
        "La configuración de autenticación no está disponible."
      );
    }

    if (new URL(apiUrl).protocol !== "https:" ||
        new URL(cognitoDomain).protocol !== "https:") {
      throw new Error("La configuración debe utilizar HTTPS.");
    }

    loginButton.disabled = false;
    await handleCallback();

  } catch (error) {
    result.textContent = error.message;
  }
}

initialize();
