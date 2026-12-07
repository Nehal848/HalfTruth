/**
 * WebRTC tactical voice mesh manager with glare-free handshake,
 * Web Audio speaking detection, and 4P comms_power degradation.
 */

export const ROLE_PRIORITY = ["hacker", "analyst", "agent", "coordinator"];

/**
 * Deterministic glare-free rule: only the higher-priority role (lower index)
 * initiates the RTCPeerConnection offer to the lower-priority role.
 */
export function shouldInitiateOffer(localRole, remoteRole) {
    const localIdx = ROLE_PRIORITY.indexOf(localRole);
    const remoteIdx = ROLE_PRIORITY.indexOf(remoteRole);
    if (localIdx === -1 || remoteIdx === -1 || localIdx === remoteIdx) {
        return false;
    }
    return localIdx < remoteIdx;
}

export function createVoiceManager({
    role,
    iceServers = [],
    sendSignal,
    onPeerState = () => {},
    onLocalState = () => {},
    RTCPeerConnectionImpl = typeof RTCPeerConnection !== "undefined" ? RTCPeerConnection : null,
    getUserMediaImpl = null,
}) {
    let localStream = null;
    let audioCtx = null;
    let localAnalyser = null;
    let speakTimer = null;
    let joined = false;
    let muted = false;
    let pushToTalk = false;
    let pttActive = false;
    let commsPower = 100;
    let commsThreshold = 0;
    let selectedDeviceId = "";
    let staticGain = null;
    let staticSource = null;

    const peers = new Map(); // remoteRole -> { pc, gainNode, filterNode, analyser, audioEl, volume }
    const peerStates = new Map(); // remoteRole -> "offline" | "connected" | "muted" | "speaking"

    function effectiveMuted() {
        if (!joined) return true;
        if (pushToTalk) return !pttActive;
        return muted;
    }

    function applyMicTrackState() {
        if (!localStream) return;
        const isMuted = effectiveMuted();
        for (const track of localStream.getAudioTracks()) {
            track.enabled = !isMuted;
        }
        const state = !joined ? "offline" : isMuted ? "muted" : "connected";
        onLocalState(state);
        sendSignal({ type: "voice_state", state });
    }

    function ensureAudioContext() {
        if (audioCtx || typeof window === "undefined") return;
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        audioCtx = new Ctx();
        // Subtle white-noise generator for 4P comms_power degradation
        const bufferSize = audioCtx.sampleRate * 2;
        const noiseBuffer = audioCtx.createBuffer(1, bufferSize, audioCtx.sampleRate);
        const data = noiseBuffer.getChannelData(0);
        for (let i = 0; i < bufferSize; i += 1) {
            data[i] = Math.random() * 2 - 1;
        }
        staticSource = audioCtx.createBufferSource();
        staticSource.buffer = noiseBuffer;
        staticSource.loop = true;

        const noiseFilter = audioCtx.createBiquadFilter();
        noiseFilter.type = "bandpass";
        noiseFilter.frequency.value = 1400;
        noiseFilter.Q.value = 1.2;

        staticGain = audioCtx.createGain();
        staticGain.gain.value = 0;

        staticSource.connect(noiseFilter);
        noiseFilter.connect(staticGain);
        staticGain.connect(audioCtx.destination);
        staticSource.start();
    }

    function playSquelch() {
        if (!audioCtx || audioCtx.state !== "running") return;
        const now = audioCtx.currentTime;
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(1150, now);
        osc.frequency.exponentialRampToValueAtTime(620, now + 0.045);
        gain.gain.setValueAtTime(0.04, now);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.05);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now);
        osc.stop(now + 0.055);
    }

    function applyCommsPowerToNodes() {
        const pct = Math.max(0, Math.min(100, Number(commsPower) || 0));
        const thresh = Math.max(0, Number(commsThreshold) || 0);
        const blackedOut = thresh > 0 && pct < thresh;
        if (staticGain && audioCtx) {
            // Subtle static when commsPower < 50% (and not completely blacked out)
            const noiseLevel = !blackedOut && pct < 50 ? ((50 - pct) / 50) * 0.035 : 0;
            staticGain.gain.setTargetAtTime(noiseLevel, audioCtx.currentTime, 0.1);
        }
        for (const peer of peers.values()) {
            if (peer.gainNode && audioCtx) {
                const targetGain = blackedOut ? 0 : (peer.volume ?? 1.0);
                peer.gainNode.gain.setTargetAtTime(targetGain, audioCtx.currentTime, 0.05);
            }
            if (peer.audioEl && !audioCtx) {
                peer.audioEl.muted = blackedOut;
            }
            if (peer.filterNode && audioCtx) {
                if (pct >= 70) {
                    peer.filterNode.type = "allpass";
                } else {
                    peer.filterNode.type = "bandpass";
                    peer.filterNode.frequency.setTargetAtTime(900 + pct * 12, audioCtx.currentTime, 0.1);
                    peer.filterNode.Q.setTargetAtTime(pct < 30 ? 2.5 : 1.0, audioCtx.currentTime, 0.1);
                }
            }
        }
    }

    function attachRemoteStream(remoteRole, stream) {
        const peer = peers.get(remoteRole);
        if (!peer) return;
        ensureAudioContext();
        if (typeof Audio !== "undefined") {
            const audioEl = new Audio();
            audioEl.srcObject = stream;
            audioEl.autoplay = true;
            // Keep unmuted only if Web AudioContext is unavailable
            audioEl.muted = Boolean(audioCtx);
            audioEl.play().catch(() => {});
            peer.audioEl = audioEl;
        }
        if (audioCtx) {
            if (audioCtx.state === "suspended") {
                audioCtx.resume().catch(() => {});
            }
            const source = audioCtx.createMediaStreamSource(stream);
            const filterNode = audioCtx.createBiquadFilter();
            const gainNode = audioCtx.createGain();
            gainNode.gain.value = peer.volume ?? 1.0;
            const analyser = audioCtx.createAnalyser();
            analyser.fftSize = 256;

            source.connect(filterNode);
            filterNode.connect(gainNode);
            gainNode.connect(analyser);
            analyser.connect(audioCtx.destination);

            peer.filterNode = filterNode;
            peer.gainNode = gainNode;
            peer.analyser = analyser;
            applyCommsPowerToNodes();
        }
    }

    function createPeerConnection(remoteRole) {
        closePeer(remoteRole);
        if (!RTCPeerConnectionImpl) return null;

        const pc = new RTCPeerConnectionImpl({ iceServers });
        const peer = { pc, volume: 1.0, gainNode: null, filterNode: null, analyser: null, audioEl: null, pendingIce: [] };
        peers.set(remoteRole, peer);

        if (localStream) {
            for (const track of localStream.getTracks()) {
                pc.addTrack(track, localStream);
            }
        }

        pc.onicecandidate = (event) => {
            if (event.candidate) {
                sendSignal({
                    type: "webrtc_ice",
                    target_role: remoteRole,
                    candidate: event.candidate.toJSON ? event.candidate.toJSON() : event.candidate,
                });
            }
        };

        pc.ontrack = (event) => {
            const stream = event.streams && event.streams[0];
            if (stream) {
                attachRemoteStream(remoteRole, stream);
            }
        };

        pc.onconnectionstatechange = () => {
            if (pc.connectionState === "failed" || pc.connectionState === "closed") {
                closePeer(remoteRole);
            }
        };

        return peer;
    }

    function closePeer(remoteRole) {
        const peer = peers.get(remoteRole);
        if (!peer) return;
        try {
            peer.pc.close();
        } catch (_err) {
            // ignore
        }
        if (peer.audioEl) {
            peer.audioEl.srcObject = null;
        }
        peers.delete(remoteRole);
    }

    async function initiateOffer(remoteRole) {
        if (!joined || !shouldInitiateOffer(role, remoteRole)) return;
        const peer = createPeerConnection(remoteRole);
        if (!peer) return;
        const offer = await peer.pc.createOffer();
        await peer.pc.setLocalDescription(offer);
        sendSignal({
            type: "webrtc_offer",
            target_role: remoteRole,
            sdp: peer.pc.localDescription,
        });
    }

    async function handleSignal(msg) {
        if (!msg || typeof msg !== "object") return;
        const { type } = msg;

        if (type === "voice_state") {
            const peerRole = msg.role;
            if (!peerRole || peerRole === role) return;
            const prevState = peerStates.get(peerRole);
            peerStates.set(peerRole, msg.state);
            onPeerState(peerRole, msg.state);
            if (joined && prevState !== msg.state && (msg.state === "connected" || msg.state === "muted")) {
                playSquelch();
            }
            if (msg.state === "offline") {
                closePeer(peerRole);
            } else if (joined && !peers.has(peerRole) && shouldInitiateOffer(role, peerRole)) {
                await initiateOffer(peerRole);
            }
            return;
        }

        const senderRole = msg.sender_role;
        if (!senderRole || senderRole === role || !joined) return;

        if (type === "webrtc_offer") {
            const peer = createPeerConnection(senderRole);
            if (!peer) return;
            await peer.pc.setRemoteDescription(msg.sdp);
            for (const cand of peer.pendingIce) {
                await peer.pc.addIceCandidate(cand).catch(() => {});
            }
            peer.pendingIce = [];
            const answer = await peer.pc.createAnswer();
            await peer.pc.setLocalDescription(answer);
            sendSignal({
                type: "webrtc_answer",
                target_role: senderRole,
                sdp: peer.pc.localDescription,
            });
        } else if (type === "webrtc_answer") {
            const peer = peers.get(senderRole);
            if (peer && msg.sdp) {
                await peer.pc.setRemoteDescription(msg.sdp);
                for (const cand of peer.pendingIce) {
                    await peer.pc.addIceCandidate(cand).catch(() => {});
                }
                peer.pendingIce = [];
            }
        } else if (type === "webrtc_ice") {
            const peer = peers.get(senderRole);
            if (peer && msg.candidate) {
                if (!peer.pc.remoteDescription) {
                    peer.pendingIce.push(msg.candidate);
                } else {
                    try {
                        await peer.pc.addIceCandidate(msg.candidate);
                    } catch (_err) {
                        // ignore stale ICE candidate
                    }
                }
            }
        }
    }

    function startSpeakingDetector() {
        if (speakTimer || !audioCtx || !localStream) return;
        const src = audioCtx.createMediaStreamSource(localStream);
        localAnalyser = audioCtx.createAnalyser();
        localAnalyser.fftSize = 256;
        src.connect(localAnalyser);

        const buf = new Uint8Array(localAnalyser.frequencyBinCount);
        speakTimer = setInterval(() => {
            if (!joined || effectiveMuted() || !localAnalyser) return;
            localAnalyser.getByteFrequencyData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i += 1) sum += buf[i];
            const avg = sum / buf.length;
            const state = avg > 14 ? "speaking" : "connected";
            onLocalState(state);
        }, 100);
    }

    async function joinComms(deviceId = selectedDeviceId) {
        if (joined) return;
        const acquireMedia =
            getUserMediaImpl ||
            (typeof navigator !== "undefined" &&
            navigator.mediaDevices &&
            typeof navigator.mediaDevices.getUserMedia === "function"
                ? (constraints) => navigator.mediaDevices.getUserMedia(constraints)
                : null);
        if (!acquireMedia) {
            throw new Error("Microphone access requires HTTPS or localhost.");
        }
        selectedDeviceId = deviceId || "";
        const audioConstraints = {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
        };
        if (selectedDeviceId) {
            audioConstraints.deviceId = { exact: selectedDeviceId };
        }
        localStream = await acquireMedia({ audio: audioConstraints });
        joined = true;
        ensureAudioContext();
        if (audioCtx && audioCtx.state === "suspended") {
            await audioCtx.resume();
        }
        startSpeakingDetector();
        applyMicTrackState();

        for (const [peerRole, state] of peerStates.entries()) {
            if (state !== "offline" && shouldInitiateOffer(role, peerRole)) {
                await initiateOffer(peerRole);
            }
        }
    }

    function leaveComms() {
        joined = false;
        if (speakTimer) {
            clearInterval(speakTimer);
            speakTimer = null;
        }
        for (const remoteRole of Array.from(peers.keys())) {
            closePeer(remoteRole);
        }
        if (localStream) {
            for (const track of localStream.getTracks()) {
                track.stop();
            }
            localStream = null;
        }
        if (staticSource) {
            try {
                staticSource.stop();
            } catch (_err) {
                // ignore
            }
            staticSource = null;
        }
        if (audioCtx) {
            audioCtx.close().catch(() => {});
            audioCtx = null;
        }
        onLocalState("offline");
        sendSignal({ type: "voice_state", state: "offline" });
    }

    return {
        joinComms,
        leaveComms,
        handleSignal,
        toggleMute() {
            muted = !muted;
            applyMicTrackState();
            return muted;
        },
        setMuted(val) {
            muted = Boolean(val);
            applyMicTrackState();
        },
        setPushToTalk(val) {
            pushToTalk = Boolean(val);
            applyMicTrackState();
        },
        setPttActive(val) {
            pttActive = Boolean(val);
            if (pushToTalk) applyMicTrackState();
        },
        setPeerVolume(remoteRole, vol) {
            const peer = peers.get(remoteRole);
            if (peer) {
                peer.volume = Math.max(0, Math.min(1.5, Number(vol)));
                if (peer.gainNode && audioCtx) {
                    peer.gainNode.gain.setTargetAtTime(peer.volume, audioCtx.currentTime, 0.05);
                }
            }
        },
        setCommsPower(pct, threshold = commsThreshold) {
            commsPower = pct;
            commsThreshold = threshold;
            applyCommsPowerToNodes();
        },
        async listAudioInputs() {
            if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return [];
            const devices = await navigator.mediaDevices.enumerateDevices();
            return devices.filter((d) => d.kind === "audioinput");
        },
        async setInputDevice(deviceId) {
            selectedDeviceId = deviceId || "";
            if (!joined) return;
            leaveComms();
            await joinComms(selectedDeviceId);
        },
        isJoined: () => joined,
        getPeerCount: () => peers.size,
    };
}
