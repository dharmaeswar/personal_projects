import ast
BANNED={"time.time":"ctx.now()","random.random":"ctx.random()","uuid.uuid4":"ctx.uuid()","datetime.now":"ctx.now()"}
def check_source(source):
    """Static non-determinism lint for workflow code (AST walk)."""
    tree=ast.parse(source); findings=[]
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):
            dotted=f"{getattr(node.func.value,'id','')}.{node.func.attr}"
            if dotted in BANNED: findings.append({"call":dotted,"line":node.lineno,"use_instead":BANNED[dotted]})
    return findings
