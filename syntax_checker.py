import os
import py_compile
import sys

def check_file(file_path):
    try:
        py_compile.compile(file_path, doraise=True)
        return None
    except py_compile.PyCompileError as e:
        return str(e)
    except Exception as e:
        return f"Error checking {file_path}: {str(e)}"

def scan_directory(directory):
    problems = {}
    for root, _, files in os.walk(directory):
        for file in files:
            if file.endswith(".py"):
                file_path = os.path.join(root, file)
                error = check_file(file_path)
                if error:
                    problems[file_path] = error
    return problems

if __name__ == "__main__":
    directory = sys.argv[1] if len(sys.argv) > 1 else "."
    problems = scan_directory(directory)
    
    if problems:
        print(f"Found {len(problems)} files with syntax errors:")
        for file_path, error in problems.items():
            print(f"\n{file_path}:")
            print(f"  {error}")
    else:
        print("No syntax errors found!")
