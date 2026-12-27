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
    regions_only = len(sys.argv) > 1 and sys.argv[1] == "--regions-only"
    detector_only = len(sys.argv) > 1 and sys.argv[1] == "--detector-only"
    models = [("detector", sys.argv[2])] if detector_only or regions_only else zip(("lama", "detector"), sys.argv[1:3])
    for key, path in models:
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
        if regions_only:
            from haizflow.pipeline.huaha_detector import regions_from_probability
            shape = request["shape"]
            if len(shape) != 3 or shape[2] != 3 or not (0 < shape[0] * shape[1] <= 4_000_000):
                raise ValueError("Invalid detector image shape")
            image = np.frombuffer(read_exact(inp, int(np.prod(shape))), dtype=np.uint8).reshape(shape)
            tensor = np.ascontiguousarray((image[:, :, ::-1].astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)[None])
            session = sessions["detector"]
            probability = session.run(None, {session.get_inputs()[0].name: tensor})[0][0, 0]
            regions = regions_from_probability(probability, request["width"], request["height"], separate_lines=True)
            send(out, {"regions": regions or []})
            continue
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
