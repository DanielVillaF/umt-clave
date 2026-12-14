import torch,sys,onnx,numpy as np; from model import Net
n=Net(); n.load_state_dict(torch.load(sys.argv[1],map_location="cpu")); n.eval()
torch.onnx.export(n,torch.zeros(1,500,47),sys.argv[2],input_names=["x"],output_names=["y"],dynamic_axes={"x":{1:"t"},"y":{1:"t"}},opset_version=17,dynamo=False)
import os; print(os.path.getsize(sys.argv[2]))
