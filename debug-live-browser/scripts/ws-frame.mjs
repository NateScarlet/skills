// WebSocket 帧编解码（RFC 6455）。服务端只发不掩码的完整帧；读取端负责
// 解掩码、拼接分片、处理 16/64 位长度。控制帧允许夹在分片之间。
export const OPCODE = { text: 0x1, close: 0x8, ping: 0x9, pong: 0xa };

export function encodeFrame(opcode, payload = Buffer.alloc(0)) {
    const len = payload.length;
    let header;
    if (len < 126) {
        header = Buffer.from([0x80 | opcode, len]);
    } else if (len < 65536) {
        header = Buffer.alloc(4);
        header[0] = 0x80 | opcode;
        header[1] = 126;
        header.writeUInt16BE(len, 2);
    } else {
        header = Buffer.alloc(10);
        header[0] = 0x80 | opcode;
        header[1] = 127;
        header.writeUInt32BE(0, 2);
        header.writeUInt32BE(len, 6);
    }
    return Buffer.concat([header, payload]);
}

// 关闭帧带 2 字节状态码；1000 正常关闭，1001 表示服务端离去。
export function closeFrame(code = 1000) {
    const payload = Buffer.alloc(2);
    payload.writeUInt16BE(code, 0);
    return encodeFrame(OPCODE.close, payload);
}

// 返回一个 push(chunk) 函数。数据帧拼成完整消息后才回调，控制帧原样回调。
export function createFrameReader(onFrame) {
    let buffer = Buffer.alloc(0);
    let fragments = [];
    let fragOpcode = 0;

    const deliver = ({ fin, opcode, payload }) => {
        if (opcode >= 0x8) {
            onFrame({ opcode, payload });
            return;
        }
        if (opcode !== 0x0) {
            fragments = [payload];
            fragOpcode = opcode;
        } else {
            fragments.push(payload);
        }
        if (!fin) return;
        const message = Buffer.concat(fragments);
        fragments = [];
        onFrame({ opcode: fragOpcode, payload: message });
    };

    return (chunk) => {
        buffer = Buffer.concat([buffer, chunk]);
        for (;;) {
            if (buffer.length < 2) return;
            const b0 = buffer[0];
            const b1 = buffer[1];
            const fin = (b0 & 0x80) !== 0;
            const opcode = b0 & 0x0f;
            const masked = (b1 & 0x80) !== 0;
            let len = b1 & 0x7f;
            let offset = 2;
            if (len === 126) {
                if (buffer.length < 4) return;
                len = buffer.readUInt16BE(2);
                offset = 4;
            } else if (len === 127) {
                if (buffer.length < 10) return;
                len = buffer.readUInt32BE(2) * 2 ** 32 + buffer.readUInt32BE(6);
                offset = 10;
            }
            const maskOffset = offset;
            if (masked) offset += 4;
            if (buffer.length < offset + len) return;
            const payload = Buffer.from(buffer.subarray(offset, offset + len));
            if (masked) {
                const mask = buffer.subarray(maskOffset, maskOffset + 4);
                for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i & 3];
            }
            buffer = buffer.subarray(offset + len);
            deliver({ fin, opcode, payload });
        }
    };
}
