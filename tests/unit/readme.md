单个节点测试命令：
pytest tests/unit/test_constraint_normalizer.py -v
unit/下所有节点测试命令：
pytest tests/unit/ -v

测试报错类型：
KeyError：没有这个key键
AssertionError：断言失败，预期结果和实际结果不一致（换而言之，我认为这个测试应该通过，实则失败了）
