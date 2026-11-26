import { test } from "node:test";
import assert from "node:assert/strict";
import { createFrameReader, closeFrame, encodeFrame, OPCODE } from "./ws-frame.mjs";

const MASK = [0x12, 0x34, 0x56, 0x78];

function clientFrame(opcode, payload, { fin = true, mask = MASK } = {}) {
    const data = Buffer.from(payload);
    const head = [(fin ? 0x80 : 0) | opcode];
    if (data.length < 126) {
        head.push(0x80 | data.length);
    } else if (data.length < 65536) {
        head.push(0x80 | 126, (data.length >> 8) & 0xff, data.length & 0xff);
    } else {
        const length = Buffer.alloc(8);
        length.writeUInt32BE(0, 0);
        length.writeUInt32BE(data.length, 4);
        head.push(0x80 | 127, ...length);
    }
    const masked = Buffer.from(data.map((byte, index) => byte ^ mask[index & 3]));
    return Buffer.concat([Buffer.from(head), Buffer.from(mask), masked]);
}

function collect() {
    const frames = [];
    const push = createFrameReader((frame) => frames.push({ ...frame, payload: frame.payload.toString("utf8") }));
    return { frames, push };
}

test("decodes a single masked text frame", () => {
    const { frames, push } = collect();
    push(clientFrame(0x1, "hello"));
    assert.deepEqual(frames, [{ opcode: 0x1, payload: "hello" }]);
});

test("reassembles fragmented messages and passes control frames through", () => {
    const { frames, push } = collect();
    push(clientFrame(0x1, "he", { fin: false }));
    push(clientFrame(0x9, "pp"));
    push(clientFrame(0x0, "llo", { fin: true }));
    assert.deepEqual(frames, [
        { opcode: 0x9, payload: "pp" },
        { opcode: 0x1, payload: "hello" },
    ]);
});

test("handles 16-bit payload lengths", () => {
    const { frames, push } = collect();
    const text = "x".repeat(300);
    push(clientFrame(0x1, text));
    assert.deepEqual(frames, [{ opcode: 0x1, payload: text }]);
});

test("survives byte-by-byte delivery", () => {
    const { frames, push } = collect();
    const frame = clientFrame(0x1, "split");
    for (const byte of frame) push(Buffer.from([byte]));
    assert.deepEqual(frames, [{ opcode: 0x1, payload: "split" }]);
});

test("encodes unmasked server frames with the right length form", () => {
    const short = encodeFrame(0x1, Buffer.from("hi"));
    assert.deepEqual([...short.subarray(0, 2)], [0x81, 0x02]);

    const medium = encodeFrame(0x1, Buffer.alloc(200));
    assert.deepEqual([...medium.subarray(0, 4)], [0x81, 126, 0x00, 0xc8]);

    const large = encodeFrame(0x1, Buffer.alloc(70000));
    assert.deepEqual([...large.subarray(0, 10)], [0x81, 127, 0, 0, 0, 0, 0, 1, 0x11, 0x70]);
    assert.equal(large.length, 10 + 70000);
});

test("close frame carries its status code", () => {
    assert.deepEqual([...closeFrame(1001)], [0x88, 0x02, 0x03, 0xe9]);
    assert.deepEqual([...closeFrame()], [0x88, 0x02, 0x03, 0xe8]);
    assert.equal(OPCODE.close, 0x8);
});
