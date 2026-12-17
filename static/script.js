const sendBtn = document.getElementById("send-btn");
const micBtn = document.getElementById("mic-btn");
const textInput = document.getElementById("command-input");
const messagesEl = document.getElementById("chat-messages");
const historyList = document.getElementById("history-list");
const orb = document.querySelector(".syra-orb");
let currentChatId = null;
let isSending = false;

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, ch => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#039;"}[ch]));
}

function showWelcome() {
    messagesEl.innerHTML = `<div class="welcome-card" id="welcome-card"><div class="welcome-icon"><i class="fas fa-sparkles"></i></div><h2>Welcome to SYRA</h2><p>Ask a question or give me a command. I’ll keep the context of this conversation.</p></div>`;
}

function addMessage(role, content) {
    const row = document.createElement("div");
    row.className = `message-row ${role === "user" ? "user-row" : "assistant-row"}`;
    const avatar = role === "user" ? "fa-user" : "fa-robot";
    row.innerHTML = `<div class="message-avatar"><i class="fas ${avatar}"></i></div><div class="message-content"><div class="message-author">${role === "user" ? "You" : "SYRA"}</div><div class="message-text">${escapeHtml(content).replace(/\n/g, "<br>")}</div></div>`;
    messagesEl.appendChild(row);
    messagesEl.scrollTop = messagesEl.scrollHeight;
}

async function loadChats() {
    try {
        const response = await fetch("/api/chats");
        const chats = await response.json();
        historyList.innerHTML = "";
        if (!chats.length) {
            historyList.innerHTML = `<div class="empty-history">No conversations yet</div>`;
            return;
        }
        chats.forEach(chat => {
            const item = document.createElement("button");
            item.className = `history-item ${chat.id === currentChatId ? "active" : ""}`;
            item.innerHTML = `<i class="far fa-message"></i><span>${escapeHtml(chat.title || "New Chat")}</span>`;
            item.title = chat.title || "New Chat";
            item.addEventListener("click", () => openChat(chat.id));
            historyList.appendChild(item);
        });
    } catch (error) {
        historyList.innerHTML = `<div class="empty-history">Could not load chats</div>`;
    }
}

async function createNewChat() {
    currentChatId = null;
    showWelcome();
    textInput.value = "";
    await loadChats();
    textInput.focus();
}

async function openChat(chatId) {
    try {
        const response = await fetch(`/api/chats/${encodeURIComponent(chatId)}`);
        if (!response.ok) throw new Error("Chat could not be opened");
        const data = await response.json();
        currentChatId = chatId;
        messagesEl.innerHTML = "";
        if (!data.messages.length) showWelcome();
        data.messages.forEach(message => addMessage(message.role, message.content));
        await loadChats();
    } catch (error) {
        alert("Unable to open this conversation. Please refresh and try again.");
    }
}

async function processCommand(command) {
    if (isSending || !command.trim()) return;
    isSending = true;
    sendBtn.disabled = true;
    addMessage("user", command);
    orb.className = "syra-orb thinking";
    const typing = document.createElement("div");
    typing.className = "typing-indicator";
    typing.id = "typing-indicator";
    typing.innerHTML = `<span></span><span></span><span></span><small>SYRA is thinking</small>`;
    messagesEl.appendChild(typing);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    try {
        const response = await fetch("/command", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({command, conversation_id: currentChatId})
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Request failed");
        currentChatId = data.conversation_id;
        document.getElementById("typing-indicator")?.remove();
        addMessage("assistant", data.response);
        await loadChats();
        handleOpenLink(data.response);
        orb.className = "syra-orb speaking";
        const speech = new SpeechSynthesisUtterance(data.response);
        speech.lang = "en-IN";
        speech.onend = () => { orb.className = "syra-orb idle"; };
        speech.onerror = () => { orb.className = "syra-orb idle"; };
        speechSynthesis.cancel();
        speechSynthesis.speak(speech);
    } catch (error) {
        document.getElementById("typing-indicator")?.remove();
        addMessage("assistant", `Sorry, something went wrong: ${error.message}`);
        orb.className = "syra-orb idle";
    } finally {
        isSending = false;
        sendBtn.disabled = false;
        textInput.focus();
    }
}

function handleOpenLink(reply) {
    const links = {
        "Opening Google": "https://www.google.com",
        "Opening YouTube": "https://www.youtube.com",
        "Opening Gmail": "https://mail.google.com",
        "Opening ChatGPT": "https://chatgpt.com",
        "Opening LinkedIn": "https://www.linkedin.com",
        "Opening Weather": "https://www.google.com/search?q=weather"
    };
    if (links[reply]) window.open(links[reply], "_blank", "noopener");
}

sendBtn.addEventListener("click", () => {
    const command = textInput.value.trim();
    if (command) {
        textInput.value = "";
        processCommand(command);
    }
});

textInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendBtn.click();
    }
});

document.getElementById("new-chat").addEventListener("click", createNewChat);
document.getElementById("clear-history").addEventListener("click", async () => {
    if (!confirm("Delete all saved conversations? This cannot be undone.")) return;
    const response = await fetch("/api/chats", {method: "DELETE"});
    if (response.ok) {
        currentChatId = null;
        showWelcome();
        await loadChats();
    } else {
        alert("Could not clear chat history.");
    }
});

micBtn.addEventListener("click", () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        addMessage("assistant", "Speech recognition is not supported in this browser. Please use Chrome or type your message.");
        return;
    }
    const recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.onstart = () => { orb.className = "syra-orb listening"; };
    recognition.onresult = event => {
        const command = event.results[0][0].transcript.trim();
        if (/hey\s+(syra|sira|syria|saira|sara)/i.test(command)) {
            const cleaned = command.replace(/hey\s+(syra|sira|syria|saira|sara)/i, "").trim();
            if (cleaned) processCommand(cleaned);
            else {
                addMessage("assistant", "Hi! How can I help you?");
                const speech = new SpeechSynthesisUtterance("Hi! How can I help you?");
                speech.lang = "en-IN";
                speechSynthesis.speak(speech);
                orb.className = "syra-orb idle";
            }
        } else processCommand(command);
    };
    recognition.onerror = event => {
        orb.className = "syra-orb idle";
        addMessage("assistant", `Microphone error: ${event.error}`);
    };
    recognition.onend = () => { if (orb.classList.contains("listening")) orb.className = "syra-orb idle"; };
    recognition.start();
});

function updateTime() {
    const now = new Date();
    document.getElementById("datetime").textContent = now.toLocaleDateString("en-IN", {day:"2-digit", month:"short", year:"numeric"}) + "  •  " + now.toLocaleTimeString("en-IN", {hour:"2-digit", minute:"2-digit", second:"2-digit"});
}
setInterval(updateTime, 1000);
updateTime();
loadChats();

// Existing animated SYRA orb (Three.js shader) retained.
const canvas = document.getElementById("siriCanvas");
if (canvas && window.THREE) {
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(75, 1, 0.1, 1000);
    const renderer = new THREE.WebGLRenderer({canvas, alpha: true, antialias: true});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(220, 220);
    const geometry = new THREE.SphereGeometry(1.4, 128, 128);
    const material = new THREE.ShaderMaterial({
        uniforms: {time: {value: 0}},
        vertexShader: `varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }`,
        fragmentShader: `
            uniform float time; varying vec2 vUv;
            void main(){
                vec2 uv=vUv-0.5; float r=length(uv);
                float w1=sin(12.0*r-time*1.5);
                float w2=sin(20.0*uv.x+time*1.2);
                float w3=sin(20.0*uv.y-time*1.2);
                vec3 red=vec3(0.95,0.15,0.25);
                vec3 green=vec3(0.10,0.55,0.28);
                vec3 blue=vec3(0.20,0.35,0.55);
                vec3 color=red*(0.5+0.5*sin(w1))+green*(0.5+0.5*sin(w2))+blue*(0.5+0.5*sin(w3));
                color*=0.45;
                float alpha=smoothstep(0.60,0.15,r);
                color+=vec3(1.0)*smoothstep(0.25,0.0,r)*0.35;
                gl_FragColor=vec4(color,alpha);
            }
        `,
        transparent: true
    });
    const orbMesh = new THREE.Mesh(geometry, material);
    scene.add(orbMesh);
    camera.position.z = 4;
    function animate() {
        requestAnimationFrame(animate);
        material.uniforms.time.value += 0.10;
        orbMesh.rotation.y += 0.002;
        renderer.render(scene, camera);
    }
    animate();
}
