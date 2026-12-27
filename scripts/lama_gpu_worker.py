"""Isolated CUDA ONNX worker. The wire format is length-prefixed JSON + float32."""
import json
import struct
import sys


def read_exact(stream, size):
    data = bytearray()
    while len(data) < size:
        block = stream.read(size - len(data))
        if not block:
            raise EOFError
        data.extend(block)
    return bytes(data)


def receive(stream):
    size = struct.unpack("<I", read_exact(stream, 4))[0]
    if size > 65536:
        raise ValueError("Invalid header size")
    return json.loads(read_exact(stream, size))


def send(stream, value):
    data = json.dumps(value, ensure_ascii=True).encode("ascii")
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def main():
    if sys.platform == "win32" and "--smoke" not in sys.argv:
        import msvcrt
        import os
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    import numpy as np
    import onnxruntime as ort

    if "CUDAExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("CUDA execution provider is missing")
    if "--smoke" in sys.argv:
        print("LaMa CUDA runtime available", flush=True)
        return
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    sessions = {}
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    for key, path in zip(("lama", "detector"), sys.argv[1:3]):
        session = ort.InferenceSession(path, sess_options=options, providers=[
            ("CUDAExecutionProvider", {"device_id": 0, "cudnn_conv_algo_search": "HEURISTIC"})])
        session.disable_fallback()
        if "CUDAExecutionProvider" not in session.get_providers():
            raise RuntimeError("CUDA initialization failed")
        sessions[key] = session
    send(out, {"ready": True, "inputs": {k: [i.name for i in s.get_inputs()] for k, s in sessions.items()}})
    while True:
        try:
            request = receive(inp)
        except EOFError:
            return
        arrays = {}
        for name, shape in request["shapes"].items():
            count = int(np.prod(shape))
            arrays[name] = np.frombuffer(read_exact(inp, count * 4), dtype="<f4").reshape(shape)
        result = np.ascontiguousarray(sessions[request["model"]].run(None, arrays)[0], dtype="<f4")
        send(out, {"shape": list(result.shape)})
        out.write(result.tobytes())
        out.flush()


if __name__ == "__main__":
    main()
