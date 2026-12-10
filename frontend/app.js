
function normalizePlate(value) {
  const candidate = value.trim();

  if (!/^(?:[A-Z][A-Z0-9]{2}-?[0-9]{3}|[A-Z]{2}-?[0-9]{4}|[0-9]{4}-?[A-Z0-9][A-Z]|[A-Z]{3}-?[0-9]{4}|[0-9]{3}-?[A-Z]{3})$/i.test(candidate)) return "";

  return candidate.toUpperCase().replace(/-/g, "");
}

function displayPlate(value) {
  const plate = normalizePlate(value);
  if (!plate) return value;

  const split = /^[0-9]{4}[A-Z0-9][A-Z]$/.test(plate)
    ? 4
    : /^[A-Z]{2}[0-9]{4}$/.test(plate)
      ? 2 : 3;

  return plate.slice(0, split) + "-" + plate.slice(split);
}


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
  resetDriverUI();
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
  document.getElementById("face-enrollment").hidden = !isAdmin;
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
    clearCamera("plate");
    clearCamera("face");
    document.querySelector("#face-consent").checked = false;
    document.querySelector("#face-status").textContent = "";
    document.querySelector("#scan-status").textContent = "";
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

async function callApi(method, payload, query = "", route = "/vehicle-access") {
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
    apiUrl + route + query,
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

    if (normalizePlate(driverField("plate").value) === payload.plate) {
      await consultVehicle();
    }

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

    const plate = normalizePlate(originalPlate);

    const ownerName = originalOwner.trim();
    const phoneInput = document.getElementById("owner-phone");
    const consentInput = document.getElementById("whatsapp-consent");
    const phone = phoneInput.value.trim();
    const consent = consentInput.checked;

    if (phone && !/^9[0-9]{8}$/.test(phone)) {
      result.textContent = "Ingrese un celular valido de 9 digitos.";
      return;
    }

    if (phone && !consent) {
      result.textContent = "Confirme el consentimiento del propietario.";
      return;
    }

    if (!phone && consent) {
      result.textContent = "Ingrese el numero de WhatsApp.";
      return;
    }

    if (!plate) {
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
      owner_name: ownerName,
      ...(phone ? {
        owner_phone: "+51" + phone,
        whatsapp_consent: consent
      } : {})
    }, () => {
      if (plateInput.value === originalPlate &&
          ownerInput.value === originalOwner &&
          phoneInput.value.trim() === phone &&
          consentInput.checked === consent) {
        plateInput.value = "";
        ownerInput.value = "";
        phoneInput.value = "";
        consentInput.checked = false;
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
    const plate = normalizePlate(originalPlate);

    const action = actionInput.value;

    if (!plate) {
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
    payload.gate_id,
    payload.driver_id,
    payload.identity_checked,
    ...(payload.incident_confirmed ? [true] : [])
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
      'button[type="submit"]'
    );

    const plateInput = document.querySelector("#plate");
    const originalPlate = plateInput.value;

    const payload = {
      action: "record_access",
      plate: normalizePlate(originalPlate),
      event_type: document.querySelector("#event-type")
        .value.trim().toUpperCase(),
      gate_id: document.querySelector("#gate-id").value.trim(),
      driver_id: Number(driverField("access-driver").value) || null,
      identity_checked: driverField("access-identity").checked,
      incident_confirmed: driverField("exit-incident").checked
    };

    if (!requestToken || !actor || Date.now() >= expiresAt) {
      result.textContent = "Debe iniciar sesi\u00f3n nuevamente.";
      return;
    }

    if (!payload.plate) {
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

    if (payload.incident_confirmed) {
      if (payload.event_type !== "EXIT") {
        result.textContent = "La alerta solo corresponde a una salida.";
        return;
      }

      if (consultedPlate !== payload.plate) {
        result.textContent = "Consulte primero la placa.";
        return;
      }

      if (!window.confirm(
        "Confirma un incidente de identidad revisado por seguridad?"
      )) return;
    }

    if (!payload.incident_confirmed &&
        (consultedPlate !== payload.plate ||
         !payload.driver_id || !payload.identity_checked)) {
      result.textContent =
        "Consulte el vehiculo, seleccione al conductor y revise su identidad.";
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
        resetAccessDriver();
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
          displayPlate(access.plate),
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


for (const id of [
  "vehicle-plate", "status-plate", "plate", "history-plate"
]) {
  const input = document.getElementById(id);

  input.addEventListener("input", () => {
    input.value = input.value.toUpperCase();
  });

  input.addEventListener("blur", () => {
    input.value = displayPlate(input.value);
  });
}

document.querySelector("#scan-plate").addEventListener(
  "click", async () => {
    const button = document.querySelector("#scan-plate");
    const cameraKind = "plate";
    const status = document.querySelector("#scan-status");
    const file = cameras[cameraKind].file;
    const requestToken = accessToken;

    if (!file) {
      status.textContent = "Active la camara y capture una fotografia.";
      return;
    }

    if (
      !["image/jpeg", "image/png"].includes(file.type) ||
      file.size > 2 * 1024 * 1024
    ) {
      status.textContent = "Utilice JPEG o PNG de hasta 2 MB.";
      return;
    }

    button.disabled = true;
    status.textContent = "Analizando placa...";

    try {
      const image = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(
          String(reader.result).split(",")[1]
        );
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });

      if (requestToken !== accessToken) return;

      const data = await callApi(
        "POST", { image }, "", "/plate-scan"
      );

      const candidates = data.candidates || [];

      if (candidates.length !== 1) {
        status.textContent =
          "Lectura ambigua. Revise las coincidencias: " +
          candidates.map(c => displayPlate(c.plate)).join(", ") +
          ". Escriba manualmente la placa correcta.";
        return;
      }

      const detected = candidates[0];
      const plate = displayPlate(detected.plate);
      const confidence = Number(detected.confidence).toFixed(2);

      status.textContent =
        "Placa detectada: " + plate +
        " | Confianza: " + confidence + "%";

      if (window.confirm(
        "Confirme que la placa de la fotografia es " + plate
      )) {
        document.querySelector("#plate").value = plate;
        await consultVehicle();
      }

    } catch (error) {
      if (requestToken === accessToken) {
        status.textContent = error.message;
      }
    } finally {
      clearCamera(cameraKind);
      button.disabled = false;
    }
  }
);




async function processFace(action) {
    const enrollment = action === "register_reference";

    const buttons = [
      driverField("scan-face"),
      driverField("register-face")
    ];

    if (buttons.some(button => button.disabled)) return;
    const status = driverField("face-status");
    const consent = driverField("face-consent");
    const plate = normalizePlate(driverField("plate").value);
    const driverId = Number(driverField("access-driver").value);
    const file = cameras.face.file;
    const token = accessToken;
    const generation = cameras.face.generation;

    function isCurrent() {
      return token === accessToken &&
        Date.now() < expiresAt &&
        generation === cameras.face.generation &&
        consultedPlate === plate &&
        normalizePlate(driverField("plate").value) === plate &&
        Number(driverField("access-driver").value) === driverId &&
        consent.checked &&
        (!enrollment || (
          driverField("enrollment-consent").checked &&
          driverField("access-identity").checked
        ));
    }

    if (!plate || consultedPlate !== plate ||
        !Number.isSafeInteger(driverId) || driverId <= 0) {
      status.textContent = "Consulte la placa y seleccione al conductor.";
      return;
    }

    if (!consent.checked) {
      status.textContent = "Confirme el consentimiento.";
      return;
    }

    if (!file || file.type !== "image/jpeg" ||
        file.size > 2 * 1024 * 1024) {
      status.textContent = "Capture primero el rostro.";
      return;
    }

    if (enrollment) {
      if (!sessionGroups(token).includes("administradores")) {
        status.textContent = "Solo administradores.";
        return;
      }

      if (!driverField("enrollment-consent").checked ||
          !driverField("access-identity").checked) {
        status.textContent =
          "Confirme el consentimiento de registro y revise la identidad.";
        return;
      }
    }

    if (!isCurrent()) return;

    buttons.forEach(button => button.disabled = true);

    status.textContent = enrollment
      ? "Registrando referencia..."
      : "Analizando rostro...";

    try {
      const image = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(
          String(reader.result).split(",")[1]
        );
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });

      if (!isCurrent()) return;

      const data = await driverApi({
        action,
        plate,
        driver_id: driverId,
        image,
        consent: true,
        enrollment_consent: enrollment &&
          driverField("enrollment-consent").checked,
        identity_checked: driverField("access-identity").checked
      }, "/face-scan");

      if (!isCurrent()) return;

      if (data.plate !== plate || data.driver_id !== driverId) {
        throw new Error("Respuesta facial inconsistente.");
      }

      if (enrollment) {
        if (data.registered !== true) {
          throw new Error("Registro no confirmado.");
        }

        status.textContent =
          "Referencia registrada. Vigencia: 24 horas.";

        return;
      }

      const similarity = data.similarity === null
        ? "No disponible"
        : Number(data.similarity).toFixed(2) + "%";

      status.textContent =
        (data.verified ? "Coincidencia facial" : "Requiere revision") +
        " | Similitud: " + similarity +
        ". Resultado informativo. Revise la identidad del conductor.";

    } catch (error) {
      if (isCurrent()) {
        status.textContent = error.message;
      }
    } finally {
      if (generation === cameras.face.generation) {
        clearCamera("face");
        consent.checked = false;
        driverField("enrollment-consent").checked = false;
      }

      buttons.forEach(button => button.disabled = false);
    }
}

document.getElementById("scan-face").addEventListener(
  "click", () => processFace("verify")
);

document.getElementById("register-face").addEventListener(
  "click", () => processFace("register_reference")
);

document.getElementById("face-consent").addEventListener("change", () => {
  if (!driverField("face-consent").checked) {
    clearCamera("face");
    driverField("face-status").textContent = "";
  }
});

document.querySelector("#plate").addEventListener(
  "input", () => {
    document.querySelector("#face-status").textContent = "";
  }
);



const cameras = {
  plate: {stream: null, file: null, generation: 0},
  face: {stream: null, file: null, generation: 0}
};

function stopStream(kind) {
  const state = cameras[kind];

  if (state.stream) {
    state.stream.getTracks().forEach(track => track.stop());
    state.stream = null;
  }

  const video = document.getElementById(kind + "-video");
  video.srcObject = null;
  video.hidden = true;

  document.getElementById(kind + "-capture").disabled = true;
}

function clearCamera(kind) {
  const state = cameras[kind];

  state.generation++;
  stopStream(kind);

  state.file = null;

  const canvas = document.getElementById(kind + "-canvas");
  canvas.width = 1;
  canvas.height = 1;
  canvas.hidden = true;

  document.getElementById(kind + "-stop").disabled = true;
  document.getElementById(kind + "-open").disabled = false;
}

for (const kind of ["plate", "face"]) {
  const state = cameras[kind];
  const video = document.getElementById(kind + "-video");
  const canvas = document.getElementById(kind + "-canvas");
  const open = document.getElementById(kind + "-open");
  const capture = document.getElementById(kind + "-capture");
  const stop = document.getElementById(kind + "-stop");

  const status = document.getElementById(
    kind === "plate" ? "scan-status" : "face-status"
  );

  open.addEventListener("click", async () => {
    if (!accessToken || Date.now() >= expiresAt) return;

    if (document.getElementById("scan-" + kind).disabled) return;

    if (kind === "face" &&
        (!consultedPlate ||
         consultedPlate !== normalizePlate(driverField("plate").value) ||
         !driverField("access-driver").value)) {
      status.textContent = "Seleccione primero al conductor.";
      return;
    }

    if (kind === "face" &&
        !document.getElementById("face-consent").checked) {
      status.textContent = "Confirme el consentimiento primero.";
      return;
    }

    clearCamera(kind === "plate" ? "face" : "plate");
    clearCamera(kind);

    const generation = state.generation;
    const token = accessToken;

    open.disabled = true;
    stop.disabled = false;

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Camara no disponible en este navegador.");
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: {
            ideal: kind === "plate" ? "environment" : "user"
          },
          width: {ideal: 1280},
          height: {ideal: 720}
        },
        audio: false
      });

      if (generation !== state.generation ||
          token !== accessToken) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }

      state.stream = stream;
      video.srcObject = stream;
      video.hidden = false;

      await video.play();

      if (generation !== state.generation) return;

      capture.disabled = false;

      status.textContent = "Centre la imagen y presione Capturar.";

    } catch (error) {
      if (generation !== state.generation) return;
      clearCamera(kind);
      status.textContent = "No se pudo abrir la camara: " + error.message;
    }
  });

  capture.addEventListener("click", () => {
    if (!state.stream || !video.videoWidth) return;

    const generation = state.generation;

    capture.disabled = true;

    const scale = Math.min(1, 1280 / video.videoWidth);

    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);

    canvas.getContext("2d").drawImage(
      video, 0, 0, canvas.width, canvas.height
    );

    stopStream(kind);

    canvas.hidden = false;

    canvas.toBlob(blob => {
      if (generation !== state.generation) return;

      if (!blob || blob.size > 2 * 1024 * 1024) {
        clearCamera(kind);
        status.textContent = "Captura invalida. Intente nuevamente.";
        return;
      }

      state.file = blob;
      open.disabled = false;

      status.textContent = kind === "plate"
        ? "Captura lista. Presione Reconocer placa."
        : "Captura lista. Presione Verificar rostro.";

    }, "image/jpeg", 0.85);
  });

  stop.addEventListener("click", () => {
    clearCamera(kind);
    status.textContent = "Camara cerrada.";
  });
}

window.addEventListener("pagehide", () => {
  clearCamera("plate");
  clearCamera("face");
});


const driverField = id => document.getElementById(id);

let consultedPlate = "";
let lookupGeneration = 0;
const pendingDriverRequests = new Map();

function resetAccessDriver() {
  document.getElementById("exit-incident").checked = false;
  driverField("enrollment-consent").checked = false;
  clearCamera("face");
  driverField("face-consent").checked = false;
  lookupGeneration++;
  consultedPlate = "";

  driverField("access-driver").replaceChildren(
    new Option("Consulte primero la placa", "")
  );

  driverField("access-identity").checked = false;
  driverField("vehicle-lookup-status").textContent = "";
  driverField("face-status").textContent = "";
}

function resetDriverUI() {
  resetAccessDriver();
  driverField("driver-form").reset();
  driverField("driver-status").textContent = "";
  pendingDriverRequests.clear();
}

async function driverApi(payload, route = "/vehicle-access") {
  const token = accessToken;

  if (!token || Date.now() >= expiresAt) {
    setSession();
    throw new Error("Inicie sesion nuevamente.");
  }

  const response = await fetch(apiUrl + route, {
    method: "POST",
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json"
    },
    body: JSON.stringify(payload),
    cache: "no-store",
    redirect: "error"
  });

  if (token !== accessToken) {
    throw new Error("La sesion ha cambiado.");
  }

  if (response.status === 401) {
    setSession();
    throw new Error("Sesion expirada.");
  }

  const data = await response.json();

  if (token !== accessToken) {
    throw new Error("La sesion ha cambiado.");
  }

  if (!response.ok) {
    throw new Error(
      data.error || data.message || "Operacion no completada."
    );
  }

  return data;
}

function documentData() {
  const kind = driverField("driver-document-type").value;
  const number = driverField("driver-document").value.trim();

  if (kind === "DNI" && !/^[0-9]{8}$/.test(number)) {
    throw new Error("El DNI debe tener 8 digitos.");
  }

  if (kind === "CE" && !/^[0-9]{9}$/.test(number)) {
    throw new Error("El CE debe tener 9 digitos.");
  }

  return {
    document_type: kind,
    document_number: number
  };
}

for (const id of ["driver-document", "driver-document-type"]) {
  driverField(id).addEventListener("input", () => {
    for (const field of [
      "driver-names", "driver-paternal", "driver-maternal"
    ]) {
      driverField(field).value = "";
    }

    driverField("driver-identity").checked = false;
    driverField("document-consent").checked = false;
    driverField("driver-status").textContent = "";
  });
}

driverField("lookup-document").addEventListener("click", async () => {
  const button = driverField("lookup-document");
  const status = driverField("driver-status");
  const token = accessToken;

  button.disabled = true;

  try {
    const document = documentData();

    if (!driverField("document-consent").checked) {
      throw new Error("Confirme la autorizacion de consulta.");
    }

    status.textContent = "Consultando Factiliza...";

    const response = await driverApi({
      ...document,
      authorized_lookup: true
    }, "/document-lookup");

    if (token !== accessToken) return;

    const current = documentData();

    if (current.document_number !== document.document_number ||
        current.document_type !== document.document_type ||
        !driverField("document-consent").checked) {
      return;
    }

    const data = response.data;

    if (!data || data.document_number !== document.document_number ||
        data.document_type !== document.document_type) {
      throw new Error("Respuesta de documento invalida.");
    }

    driverField("driver-names").value = data.first_names || "";
    driverField("driver-paternal").value = data.paternal_surname || "";
    driverField("driver-maternal").value = data.maternal_surname || "";

    driverField("driver-identity").checked = false;

    status.textContent =
      "Datos encontrados. Compruebe el documento original.";

  } catch (error) {
    if (token === accessToken) {
      status.textContent = error.message;
    }
  } finally {
    button.disabled = false;
  }
});

async function submitDriver(action) {
  const status = driverField("driver-status");
  const token = accessToken;
  const buttons = [
    ...driverField("driver-form").querySelectorAll("button")
  ];

  buttons.forEach(button => button.disabled = true);

  try {
    const plate = normalizePlate(driverField("driver-plate").value);

    if (!plate) throw new Error("Placa invalida.");

    const payload = {
      action,
      plate,
      ...documentData()
    };

    if (action === "register_driver") {
      Object.assign(payload, {
        first_names: driverField("driver-names").value.trim(),
        paternal_surname: driverField("driver-paternal").value.trim(),
        maternal_surname: driverField("driver-maternal").value.trim(),
        relationship: driverField("driver-relationship").value,
        identity_checked: driverField("driver-identity").checked
      });

      if (!payload.first_names || !payload.identity_checked) {
        throw new Error("Complete y revise los datos del conductor.");
      }
    } else {
      if (!window.confirm("Confirma esta modificacion de autorizacion?")) {
        return;
      }
    }

    const key = JSON.stringify(payload);

    if (!pendingDriverRequests.has(key)) {
      pendingDriverRequests.set(key, crypto.randomUUID());
    }

    status.textContent = "Procesando registro...";

    const response = await driverApi({
      ...payload,
      request_id: pendingDriverRequests.get(key)
    });

    if (token !== accessToken) return;

    pendingDriverRequests.delete(key);

    status.textContent = action === "register_driver"
      ? "Conductor registrado. Pendiente de autorizacion."
      : response.authorized
        ? "Conductor autorizado correctamente."
        : "Autorizacion revocada.";

    if (normalizePlate(driverField("plate").value) === plate) {
      await consultVehicle();
    } else {
      resetAccessDriver();
    }

  } catch (error) {
    if (token === accessToken) {
      status.textContent = error.message;
    }
  } finally {
    buttons.forEach(button => button.disabled = false);
  }
}

driverField("driver-form").addEventListener("submit", event => {
  event.preventDefault();
  submitDriver("register_driver");
});

driverField("authorize-driver").addEventListener("click", () => {
  submitDriver("authorize_driver");
});

driverField("revoke-driver").addEventListener("click", () => {
  submitDriver("revoke_driver");
});

async function consultVehicle() {
  resetAccessDriver();

  const generation = lookupGeneration;
  const status = driverField("vehicle-lookup-status");
  const token = accessToken;

  const plate = normalizePlate(driverField("plate").value);

  if (!plate) {
    status.textContent = "Ingrese o escanee una placa valida.";
    return;
  }

  try {
    status.textContent = "Consultando vehiculo...";

    const response = await driverApi({
      action: "lookup_vehicle",
      plate
    });

    if (token !== accessToken ||
        generation !== lookupGeneration ||
        normalizePlate(driverField("plate").value) !== plate) {
      return;
    }

    if (response.plate !== plate) {
      throw new Error("Respuesta vehicular invalida.");
    }

    const isAdmin = sessionGroups(token).includes("administradores");

    if (isAdmin) {
      if (normalizePlate(driverField("driver-plate").value) !== plate) {
        driverField("driver-form").reset();
        driverField("driver-status").textContent = "";
      }

      driverField("driver-plate").value = displayPlate(plate);
    }

    if (!response.registered) {
      status.textContent = "Vehiculo no registrado.";

      if (isAdmin) {
        driverField("vehicle-plate").value = displayPlate(plate);
      }

      return;
    }

    consultedPlate = plate;

    if (!response.active) {
      status.textContent = "Vehiculo inactivo.";
      return;
    }

    const drivers = (response.drivers || []).filter(
      driver => driver.authorized === true &&
                driver.driver_active === true
    );

    for (const driver of drivers) {
      driverField("access-driver").add(
        new Option(
          driver.full_name + " - " +
          driver.document_type + " ****" +
          driver.document_suffix,
          String(driver.driver_id)
        )
      );
    }

    status.textContent = drivers.length
      ? "Vehiculo activo. Seleccione al conductor."
      : "Vehiculo sin conductores autorizados.";

  } catch (error) {
    if (token === accessToken &&
        generation === lookupGeneration) {
      status.textContent = error.message;
    }
  }
}

driverField("lookup-vehicle").addEventListener(
  "click", consultVehicle
);

driverField("plate").addEventListener(
  "input", resetAccessDriver
);

driverField("access-driver").addEventListener("change", () => {
  driverField("enrollment-consent").checked = false;
  driverField("face-consent").checked = false;
  driverField("access-identity").checked = false;
  driverField("face-status").textContent = "";
  clearCamera("face");
});


driverField("revoke-face").addEventListener("click", async () => {
  const status = driverField("driver-status");
  const token = accessToken;

  if (!token || !sessionGroups(token).includes("administradores")) {
    return;
  }

  const buttons = [
    ...driverField("driver-form").querySelectorAll("button")
  ];

  if (buttons.some(button => button.disabled)) return;

  buttons.forEach(button => button.disabled = true);

  try {
    const plate = normalizePlate(driverField("driver-plate").value);

    if (!plate) throw new Error("Ingrese una placa valida.");

    const document = documentData();

    if (!window.confirm(
      "Confirma retirar el consentimiento y eliminar la referencia facial?"
    )) return;

    status.textContent = "Eliminando referencia facial...";

    const data = await driverApi({
      action: "revoke_reference",
      plate,
      ...document
    }, "/face-scan");

    if (token !== accessToken) return;

    if (data.revoked !== true || data.deleted !== true) {
      throw new Error("Eliminacion no confirmada.");
    }

    resetAccessDriver();

    status.textContent =
      "Referencia eliminada. La revision documental sigue disponible.";

  } catch (error) {
    if (token === accessToken) {
      status.textContent = error.message;
    }
  } finally {
    buttons.forEach(button => button.disabled = false);
  }
});


initialize();


// Navegacion interna de ARTECO.
(function setupArtecoMenu() {
  const protectedControls =
    document.getElementById("protected-controls");

  const adminControls =
    document.getElementById("admin-controls");

  const pages =
    document.querySelectorAll("[data-menu-page]");

  const buttons =
    document.querySelectorAll("[data-menu-target]");

  const faceDetails =
    document.getElementById("face-details");

  let currentPage = "home";

  function isAdmin() {
    return !protectedControls.hidden &&
           !adminControls.hidden &&
           !adminControls.disabled;
  }

  function stopCamera(name) {
    const button =
      document.getElementById(name + "-stop");

    if (button && !button.matches(":disabled")) {
      button.click();
    }
  }

  function navigate(target) {
    const requiresAdmin =
      ["vehicles", "drivers"].includes(target);

    if (requiresAdmin && !isAdmin()) {
      target = "home";
    }

    const page = target === "face" ? "access" : target;

    if (page !== "access") {
      stopCamera("plate");
      stopCamera("face");
      faceDetails.open = false;
    }

    if (page === "access") {
      faceDetails.open = target === "face";
    }

    pages.forEach(section => {
      section.hidden = section.dataset.menuPage !== page;
    });

    adminControls.classList.toggle(
      "menu-inactive",
      !["vehicles", "drivers"].includes(page)
    );

    buttons.forEach(button => {
      if (button.closest("nav")) {
        const active = button.dataset.menuTarget === target;

        button.classList.toggle("menu-active", active);

        if (active) {
          button.setAttribute("aria-current", "page");
        } else {
          button.removeAttribute("aria-current");
        }
      }
    });

    currentPage = target;

    if (target === "face") {
      faceDetails.scrollIntoView({
        block: "nearest",
        behavior: "auto"
      });
    }
  }

  function syncPermissions() {
    document.querySelectorAll("[data-menu-admin]")
      .forEach(element => {
        element.hidden = !isAdmin();
      });

    if (
      protectedControls.hidden ||
      (!isAdmin() &&
        ["vehicles", "drivers"].includes(currentPage))
    ) {
      navigate("home");
    }
  }

  buttons.forEach(button => {
    button.addEventListener("click", () => {
      navigate(button.dataset.menuTarget);
    });
  });

  faceDetails.addEventListener("toggle", () => {
    if (!faceDetails.open) stopCamera("face");
  });

  const observer = new MutationObserver(syncPermissions);

  [protectedControls, adminControls].forEach(element => {
    observer.observe(element, {
      attributes: true,
      attributeFilter: ["hidden", "disabled"]
    });
  });

  navigate("home");
  syncPermissions();
})();


(function setupExitIncident() {
  const eventType = document.getElementById("event-type");
  const checkbox = document.getElementById("exit-incident");
  const panel = document.getElementById("exit-incident-panel");

  function syncIncident() {
    checkbox.checked = false;
    panel.hidden = eventType.value !== "EXIT";
  }

  eventType.addEventListener("change", syncIncident);

  document.getElementById("access-form")
    .addEventListener("reset", () => queueMicrotask(syncIncident));

  syncIncident();
})();


document.getElementById("owner-phone")
  .addEventListener("input", (event) => {
    event.target.value = event.target.value
      .replace(/[^0-9]/g, "")
      .slice(0, 9);
  });
