"""Check source files locally before allocating rendering time."""
import argparse
from src.e3.gdb import check_files, MICHIGAN, PRW

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Also check external basins")
    args = parser.parse_args()
    for folder in ([MICHIGAN, PRW] if args.all else [MICHIGAN]):
        print(folder, len(check_files(folder)), "verified")
