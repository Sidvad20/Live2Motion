"""Repack the models that judge photos, so that the app can run them with numpy alone.

Usage: python packaging/pack_models.py face_landmarker.task nima_aesthetic_fp16.tflite live2motion_models.npz

Only needed to rebuild live2motion_models.npz, which is kept in the repository.
Needs `pip install tflite`. The models are Apache-2.0: Google's MediaPipe Face
Landmarker, and idealo's NIMA aesthetic model as converted by LiteRT Community.
https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
https://huggingface.co/litert-community/NIMA-LiteRT/resolve/main/nima_aesthetic_fp16.tflite
"""
import io
import json
import sys
import zipfile

import numpy as np
import tflite

MODELS = {"detector": "face_detector.tflite", "landmarks": "face_landmarks_detector.tflite",
          "expression": "face_blendshapes.tflite"}
CODES = {value: name for name, value in vars(tflite.BuiltinOperator).items() if isinstance(value, int)}
TYPES = {tflite.TensorType.FLOAT32: np.float32, tflite.TensorType.FLOAT16: np.float16, tflite.TensorType.INT32: np.int32}


def settings(op, kind):
    """The options of one step that change its result."""
    raw = op.BuiltinOptions()
    if kind in ("CONV_2D", "DEPTHWISE_CONV_2D", "MAX_POOL_2D"):
        options = {"CONV_2D": tflite.Conv2DOptions, "DEPTHWISE_CONV_2D": tflite.DepthwiseConv2DOptions,
                   "MAX_POOL_2D": tflite.Pool2DOptions}[kind]()
        options.Init(raw.Bytes, raw.Pos)
        found = {"stride": [options.StrideH(), options.StrideW()], "same": options.Padding() == tflite.Padding.SAME}
        if kind == "MAX_POOL_2D":
            found["size"] = [options.FilterHeight(), options.FilterWidth()]
        else:
            assert options.DilationHFactor() == options.DilationWFactor() == 1
        activation = options.FusedActivationFunction()
    elif kind in ("ADD", "SUB", "MUL", "DIV", "CONCATENATION"):
        options = {"ADD": tflite.AddOptions, "SUB": tflite.SubOptions, "MUL": tflite.MulOptions, "DIV": tflite.DivOptions,
                   "CONCATENATION": tflite.ConcatenationOptions}[kind]()
        found, activation = {}, 0
        if raw is not None:
            options.Init(raw.Bytes, raw.Pos)
            activation = options.FusedActivationFunction()
            if kind == "CONCATENATION":
                found["axis"] = options.Axis()
    elif kind in ("MEAN", "SUM"):
        options = tflite.ReducerOptions()
        options.Init(raw.Bytes, raw.Pos)
        return {"keep": bool(options.KeepDims())}
    elif kind == "FULLY_CONNECTED":
        options = tflite.FullyConnectedOptions()
        options.Init(raw.Bytes, raw.Pos)
        found, activation = {}, options.FusedActivationFunction()
    elif kind == "STRIDED_SLICE":
        options = tflite.StridedSliceOptions()
        options.Init(raw.Bytes, raw.Pos)
        assert not options.EllipsisMask() and not options.NewAxisMask()
        return {"begin_mask": options.BeginMask(), "end_mask": options.EndMask(), "shrink": options.ShrinkAxisMask()}
    else:
        return {}
    # No activation, RELU, or RELU6: the most that a value may be.
    return {**found, "top": {0: None, 1: 1e30, 3: 6}[activation]}


def pack(name, data, arrays):
    model = tflite.Model.GetRootAsModel(data, 0)
    graph = model.Subgraphs(0)
    alias, steps = {}, []
    for number in range(graph.TensorsLength()):
        tensor = graph.Tensors(number)
        content = model.Buffers(tensor.Buffer()).DataAsNumpy()
        if isinstance(content, np.ndarray) and content.size:
            shape = tensor.ShapeAsNumpy() if tensor.ShapeLength() else ()
            arrays[f"{name}/{number}"] = np.frombuffer(content.tobytes(), TYPES[tensor.Type()]).reshape(shape)
    for number in range(graph.OperatorsLength()):
        op = graph.Operators(number)
        code = model.OperatorCodes(op.OpcodeIndex())
        kind = CODES[max(code.BuiltinCode(), code.DeprecatedBuiltinCode())]
        inputs = [alias.get(int(i), int(i)) for i in op.InputsAsNumpy()]
        output = int(op.Outputs(0))
        if kind == "DEQUANTIZE":        # weights stored as float16
            alias[output] = inputs[0]
            continue
        if kind == "RESHAPE":           # every shape here is fixed
            steps.append([kind, inputs[:1], output, {"shape": graph.Tensors(output).ShapeAsNumpy().tolist()}])
            continue
        steps.append([kind, inputs, output, settings(op, kind)])
    return {"input": int(graph.Inputs(0)), "outputs": [int(i) for i in graph.OutputsAsNumpy()], "steps": steps}


def main():
    faces, beauty, target = sys.argv[1:]
    arrays, plan = {}, {}
    with zipfile.ZipFile(faces) as task:
        for name, file in MODELS.items():
            plan[name] = pack(name, task.read(file), arrays)
    with open(beauty, "rb") as stream:
        plan["beauty"] = pack("beauty", stream.read(), arrays)
    arrays["plan"] = np.frombuffer(json.dumps(plan).encode(), np.uint8)
    packed = io.BytesIO()
    np.savez_compressed(packed, **arrays)
    with open(target, "wb") as stream:
        stream.write(packed.getvalue())
    print(f"{target}: {len(packed.getvalue()) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
