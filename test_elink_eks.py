"""Tests for ECS app-level validation and the 0.3 stream adapter."""
import unittest
from ELink_Manager import validate_args

class TestValidation(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(validate_args("spill_sang",["Test",1,.5,0,None,""]),
                         ["Test",True,.5,False,"",""])
        self.assertEqual(validate_args("spill_sang_fra_kort",["123"]),["min_database.db","123"])
        for command,args in [("spill_sang",["../Test",True,1,True,"",""]),
                             ("get_database",["other.db"]),("qlc_input",["/Test",256])]:
            with self.assertRaises(ValueError):validate_args(command,args)
