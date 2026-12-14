import torch,sys,os; from model import Net
n=Net(); n.load_state_dict(torch.load(sys.argv[1],map_location="cpu")); n.eval()
torch.onnx.export(n,torch.zeros(1,1,56,480),sys.argv[2],input_names=["x"],output_names=["y"],dynamic_axes={"x":{3:"w"},"y":{2:"w"}},opset_version=17,dynamo=False); print(os.path.getsize(sys.argv[2]))
