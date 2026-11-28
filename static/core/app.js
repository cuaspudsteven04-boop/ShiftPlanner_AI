(function () {
  "use strict";

  function csrfToken() {
    const match = document.cookie.match(/(^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[2]) : "";
  }

  // ---------- Constructor visual: asignación por clic o arrastrar ----------
  const board = document.getElementById("builder-board");
  if (board) {
    const assignUrl = board.dataset.assignUrl;
    let selectedWorkerId = null;

    async function assign(workerId, stationId) {
      try {
        const response = await fetch(assignUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken(),
          },
          body: JSON.stringify({ worker_id: workerId, station_id: stationId }),
        });
        const data = await response.json();
        if (data.ok) {
          window.location.reload();
        } else {
          window.alert(data.error || "No se pudo guardar la asignación.");
        }
      } catch (error) {
        window.alert("Error de red al guardar la asignación: " + error.message);
      }
    }

    document.querySelectorAll(".worker-chip").forEach((chip) => {
      chip.addEventListener("click", (event) => {
        if (event.target.closest(".chip-edit")) return;
        const workerId = chip.dataset.workerId;
        document.querySelectorAll(".worker-chip").forEach((item) => item.classList.remove("selected"));
        selectedWorkerId = selectedWorkerId === workerId ? null : workerId;
        if (selectedWorkerId) chip.classList.add("selected");
      });
      chip.addEventListener("dragstart", (event) => {
        event.dataTransfer.setData("text/plain", chip.dataset.workerId);
        event.dataTransfer.effectAllowed = "move";
      });
    });

    document.querySelectorAll(".station-card").forEach((card) => {
      const zone = card.querySelector("[data-station-drop]");
      card.addEventListener("dragover", (event) => {
        event.preventDefault();
        card.classList.add("drop-target");
      });
      card.addEventListener("dragleave", () => card.classList.remove("drop-target"));
      card.addEventListener("drop", (event) => {
        event.preventDefault();
        card.classList.remove("drop-target");
        const workerId = event.dataTransfer.getData("text/plain") || selectedWorkerId;
        if (workerId) assign(workerId, card.dataset.stationId);
      });
      card.addEventListener("click", (event) => {
        if (event.target.closest(".worker-chip") || event.target.closest("a") || event.target.closest("form")) return;
        if (selectedWorkerId) assign(selectedWorkerId, card.dataset.stationId);
      });
    });

    const pool = document.getElementById("worker-pool");
    if (pool) {
      pool.addEventListener("dragover", (event) => event.preventDefault());
      pool.addEventListener("drop", (event) => {
        event.preventDefault();
        const workerId = event.dataTransfer.getData("text/plain") || selectedWorkerId;
        if (workerId) assign(workerId, null);
      });
    }
  }

  // ---------- Asistente de texto y voz ----------
  const chatForm = document.getElementById("chat-form");
  if (chatForm) {
    const chatLog = document.getElementById("chat-log");
    const input = document.getElementById("chat-input");
    const micButton = document.getElementById("mic-btn");
    const voiceStatus = document.getElementById("voice-status");
    const endpoint = "/asistente/comando/";

    function addMessage(text, role) {
      const wrapper = document.createElement("div");
      wrapper.className = "chat-message " + role;
      const bubble = document.createElement("div");
      bubble.className = "bubble";
      bubble.textContent = text;
      wrapper.appendChild(bubble);
      chatLog.appendChild(wrapper);
      chatLog.scrollTop = chatLog.scrollHeight;
    }

    async function send(text) {
      const command = (text || "").trim();
      if (!command) return;
      addMessage(command, "user");
      input.value = "";
      try {
        const response = await fetch(endpoint, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken(),
          },
          body: JSON.stringify({ text: command }),
        });
        const data = await response.json();
        addMessage(data.reply || "El servidor no devolvió respuesta.", "assistant");
      } catch (error) {
        addMessage("No se pudo contactar con el servidor: " + error.message, "assistant");
      }
    }

    chatForm.addEventListener("submit", (event) => {
      event.preventDefault();
      send(input.value);
    });

    document.querySelectorAll(".example-btn").forEach((button) => {
      button.addEventListener("click", () => send(button.dataset.example));
    });

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      voiceStatus.textContent = "El navegador no ofrece Web Speech API; puedes escribir la orden.";
      micButton.disabled = true;
      micButton.title = "Reconocimiento de voz no disponible en este navegador";
    } else {
      const recognition = new SpeechRecognition();
      recognition.lang = "es-ES";
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;
      recognition.onstart = () => {
        micButton.classList.add("listening");
        voiceStatus.textContent = "Escuchando… di la orden en voz alta.";
      };
      recognition.onresult = (event) => {
        const transcript = event.results[0][0].transcript;
        input.value = transcript;
        voiceStatus.textContent = "Orden reconocida: " + transcript;
        send(transcript);
      };
      recognition.onerror = (event) => {
        voiceStatus.textContent = "Error de voz (" + event.error + "). Puedes escribir la orden.";
      };
      recognition.onend = () => {
        micButton.classList.remove("listening");
      };
      micButton.addEventListener("click", () => {
        try {
          recognition.start();
        } catch (error) {
          voiceStatus.textContent = "No se pudo iniciar el micrófono: " + error.message;
        }
      });
    }
  }
})();
