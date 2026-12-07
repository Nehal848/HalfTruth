/**
 * Bootstrapper loaded before Alpine initializes: registers $store.ht and active role component.
 */

import { createHalfTruthStore } from "./store.js";
import { formatRelativeTime, formatTime } from "./ui.js";
import { createVoiceManager } from "./voice.js";

function bootstrapHalfTruth(Alpine) {
    const el = document.getElementById("ht-bootstrap");
    if (!el) {
        return;
    }
    const bootstrap = JSON.parse(el.textContent);
    const store = createHalfTruthStore(bootstrap);
    Alpine.store("ht", store);

    const voiceStore = {
        joined: false,
        muted: false,
        ptt: false,
        error: "",
        localState: "offline",
        devices: [],
        selectedDeviceId: "",
        peerVolumes: { hacker: 1.0, analyst: 1.0, agent: 1.0, coordinator: 1.0 },
        peerStates: { hacker: "offline", analyst: "offline", agent: "offline", coordinator: "offline" },
        _mgr: null,
        _ensureMgr() {
            if (!this._mgr) {
                this._mgr = createVoiceManager({
                    role: bootstrap.role,
                    iceServers: bootstrap.iceServers || [],
                    sendSignal: (msg) => store.sendRaw && store.sendRaw(msg),
                    onLocalState: (st) => {
                        this.localState = st;
                    },
                    onPeerState: (r, st) => {
                        this.peerStates[r] = st;
                    },
                });
            }
            return this._mgr;
        },
        async join() {
            this.error = "";
            try {
                await this._ensureMgr().joinComms(this.selectedDeviceId);
                this.joined = true;
                this.devices = await this._ensureMgr().listAudioInputs();
            } catch (err) {
                this.error = err && err.message ? err.message : "Microphone access denied.";
            }
        },
        async setDevice(deviceId) {
            this.selectedDeviceId = deviceId;
            if (this.joined && this._mgr) {
                await this._mgr.setInputDevice(deviceId);
            }
        },
        setPeerVolume(role, vol) {
            this.peerVolumes[role] = Number(vol);
            if (this._mgr) {
                this._mgr.setPeerVolume(role, vol);
            }
        },
        leave() {
            if (this._mgr) {
                this._mgr.leaveComms();
            }
            this.joined = false;
            this.localState = "offline";
        },
        toggleMute() {
            if (!this._mgr) return;
            this.muted = this._mgr.toggleMute();
        },
        togglePtt() {
            if (!this._mgr) return;
            this.ptt = !this.ptt;
            this._mgr.setPushToTalk(this.ptt);
        },
        handleSignal(msg) {
            this._ensureMgr().handleSignal(msg);
        },
    };
    Alpine.store("voice", voiceStore);
    store._onSignal = (msg) => voiceStore.handleSignal(msg);
    Alpine.effect(() => {
        if (store.isFinished && voiceStore.joined) {
            voiceStore.leave();
        }
        const env = store.state && store.state.environment;
        const sys = store.state && store.state.systems;
        if (voiceStore._mgr) {
            if (env && env.power && typeof env.power.comms === "number") {
                voiceStore._mgr.setCommsPower(env.power.comms, 40);
            } else if (sys && typeof sys.comms_online === "boolean") {
                voiceStore._mgr.setCommsPower(sys.comms_online ? 100 : 20, 40);
            }
        }
    });

    if (typeof window !== "undefined") {
        const isTyping = (e) => {
            const tag = e.target && e.target.tagName;
            return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target && e.target.isContentEditable);
        };
        window.addEventListener("keydown", (e) => {
            if (!voiceStore.joined || !voiceStore.ptt || isTyping(e)) return;
            if (e.code === "Space" || e.key === "v" || e.key === "V") {
                if (e.code === "Space") e.preventDefault();
                voiceStore._ensureMgr().setPttActive(true);
            }
        });
        window.addEventListener("keyup", (e) => {
            if (!voiceStore.joined || !voiceStore.ptt) return;
            if (e.code === "Space" || e.key === "v" || e.key === "V") {
                voiceStore._ensureMgr().setPttActive(false);
            }
        });
    }
    Alpine.magic("htFormatTime", () => formatTime);
    Alpine.magic("htRelativeTime", () => formatRelativeTime);

    const registers = window.__htRoleRegisters || [];
    for (const registerFn of registers) {
        registerFn(Alpine);
    }

    store.init();
}

if (typeof document !== "undefined") {
    document.addEventListener("alpine:init", () => {
        if (window.Alpine) {
            bootstrapHalfTruth(window.Alpine);
        }
    });
}
