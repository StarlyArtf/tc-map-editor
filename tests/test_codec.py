from pathlib import Path
import os
from game_fixture import GAME
import unittest
from tclevel.codec import (decode_circuit,encode_circuit,CircuitData,Component,Wire,
                           decompress_raw,compress_raw,CodecError)


class CodecTests(unittest.TestCase):
    def test_empty_v16_and_modified_fields_roundtrip(self):
        circuit=CircuitData();circuit.components=[Component(kind=79,x=-5,y=12,permanent_id=123,user_label='A',word_size=8,is_immutable=True)]
        circuit.wires=[Wire(points=[(-6,12),(-10,12),(-10,20)])]
        payload=encode_circuit(circuit);decoded=decode_circuit(payload)
        self.assertEqual(decoded.components[0].user_label,'A')
        self.assertEqual(decoded.components[0].word_size,8)
        self.assertEqual(decoded.wires[0].points,[(-6,12),(-10,12),(-10,20)])
        self.assertEqual(encode_circuit(decoded),payload)
        decoded.components[0].x=-8
        self.assertEqual(decode_circuit(encode_circuit(decoded)).components[0].x,-8)

    def test_all_installed_campaign_primary_circuits_roundtrip(self):
        game=GAME
        root=Path(game)/'campaign'
        if not root.exists():self.skipTest('installed original campaign unavailable')
        versions=set();count=0
        for file in root.glob('*/circuit.data'):
            payload=file.read_bytes()
            if not payload:continue
            with self.subTest(level=file.parent.name,version=payload[0]):
                circuit=decode_circuit(payload);versions.add(circuit.version)
                self.assertEqual(encode_circuit(circuit),payload)
                if circuit.components:
                    circuit.components[0].x+=1
                    edited=decode_circuit(encode_circuit(circuit))
                    self.assertEqual(edited.components[0].x,circuit.components[0].x)
                    self.assertEqual(len(edited.components),len(circuit.components))
            count+=1
        self.assertTrue({7,13,14,15}.issubset(versions),versions)
        self.assertGreater(count,50)

    def test_snappy_rejects_truncation_offsets_lengths_and_trailing_bytes(self):
        for bad in [b'',b'\x80',b'\x04\x01\x00',b'\x02\x00x',b'\x01\x00xx',b'\x80'*10]:
            with self.subTest(bad=bad):
                with self.assertRaises(CodecError):decompress_raw(bad)
        for size in [0,1,59,60,256,65536]:
            raw=(b'abcd'*(size//4+1))[:size]
            self.assertEqual(decompress_raw(compress_raw(raw)),raw)

    def test_unknown_version_and_truncated_records_report_errors(self):
        for payload in [b'',b'\xff\x00',b'\x10'+compress_raw(b'\0'*20),b'\x10'+compress_raw(b'\0'*65)]:
            with self.assertRaises(CodecError):decode_circuit(payload)

    def test_unknown_kind_keeps_numeric_value_and_other_fields(self):
        circuit=CircuitData(components=[Component(kind=60000,permanent_id=5,custom_string='opaque',settings=[7,9])])
        reopened=decode_circuit(encode_circuit(circuit));reopened.components[0].x=22
        edited=decode_circuit(encode_circuit(reopened))
        self.assertEqual(edited.components[0].kind,60000)
        self.assertEqual(edited.components[0].settings,[7,9])

    def test_encoder_rejects_out_of_range_and_non_octilinear_wire(self):
        for circuit in [CircuitData(components=[Component(x=40000)]),CircuitData(wires=[Wire(points=[(0,0),(4,2)])])]:
            with self.assertRaises(CodecError):encode_circuit(circuit)


if __name__=='__main__':unittest.main()
