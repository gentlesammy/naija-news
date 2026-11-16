// Test-only passive HTTP observer. No body/header inspection or handler changes.
// The production receiver, signatures and cache invalidation execute unchanged.
const http = require("node:http");
const emit = http.Server.prototype.emit;
http.Server.prototype.emit = function (event, ...args) {
  if (event === "request") {
    const [request, response] = args;
    if (request.method === "POST" && request.url === "/internal/revalidate") {
      const receivedAt = Date.now();
      response.once("finish", () => {
        process.stdout.write(
          "PHASE7_RECEIVER " +
            JSON.stringify({ received_at_ms: receivedAt, completed_at_ms: Date.now(), status: response.statusCode }) +
            "\n",
        );
      });
    }
  }
  return emit.call(this, event, ...args);
};
