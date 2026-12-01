function echoTerminal() {
    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${scheme}://${window.location.host}/ws/echo/`;

    return {
        wsUrl,
        socket: null,
        status: "connecting",
        message: "",
        logs: [],

        init() {
            this.connect();
        },

        connect() {
            this.status = "connecting";
            this.socket = new WebSocket(this.wsUrl);

            this.socket.onopen = () => {
                this.status = "connected";
                this.addLog("sys", "WebSocket connected");
            };

            this.socket.onmessage = (event) => {
                this.addLog("recv", event.data);
            };

            this.socket.onclose = () => {
                this.status = "disconnected";
                this.addLog("sys", "WebSocket disconnected");
            };

            this.socket.onerror = () => {
                this.addLog("sys", "WebSocket error");
            };
        },

        sendEcho() {
            const text = this.message.trim();
            if (!text || !this.socket || this.socket.readyState !== WebSocket.OPEN) {
                return;
            }
            const payload = JSON.stringify({ message: text });
            this.socket.send(payload);
            this.addLog("sent", payload);
            this.message = "";
        },

        sendBroadcast() {
            const text = this.message.trim();
            if (!text || !this.socket || this.socket.readyState !== WebSocket.OPEN) {
                return;
            }
            const payload = JSON.stringify({ type: "broadcast", data: text });
            this.socket.send(payload);
            this.addLog("sent", payload);
            this.message = "";
        },

        addLog(direction, text) {
            const time = new Date().toLocaleTimeString();
            this.logs.push({ time, direction, text });
        },
    };
}
