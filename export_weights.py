"""Read only the specific public Maia3 tensor archive when Torch isn't installed."""
import hashlib
import io
import pickle
import zipfile
from collections import OrderedDict
from pathlib import Path
import numpy as np


def tensor(data, offset, shape, strides, *_):
    if offset != 0:
        raise ValueError('Unexpected offset')
    array = np.frombuffer(data, dtype='<f4').reshape(shape)
    if array.strides != tuple(i*4 for i in strides):
        raise ValueError('Unexpected layout')
    return array


class Weights(pickle.Unpickler):
    def find_class(self, module, name):
        return {('torch._utils', '_rebuild_tensor_v2'):tensor,
                ('collections','OrderedDict'):OrderedDict,
                ('torch','FloatStorage'):'float32'}[module,name]

    def persistent_load(self, item):
        kind, dtype, idx, device, n = item
        if kind != 'storage' or dtype != 'float32' or not idx.isdigit():
            raise ValueError('Expected float storage')
        return self.archive.read('maia3-5m/data/'+idx)


if __name__ == '__main__':
    data = Path('vendor/model/maia3-5m.pt').read_bytes()
    if hashlib.sha256(data).hexdigest() != 'ba14208b2992d85502f5fb501934abf6aaaeb355e9f3fdf90e326911f562524f':
        raise ValueError('Unknown checkpoint')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        reader = Weights(io.BytesIO(archive.read('maia3-5m/data.pkl')))
        reader.archive = archive
        weights = {k.replace('smolgen','gab'):v for k,v in reader.load().items()}
        np.savez('maia5.npz', **{k:v for k,v in weights.items() if not k.endswith('.gab_weight')})
