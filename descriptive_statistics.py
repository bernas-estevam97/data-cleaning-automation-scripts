"""Terminal edition of src/desc_analysis.py. Keep both in sync."""
import os
import re
import pandas as pd
from multiprocessing import Pool, freeze_support

STAT_SHEETS = {
    "mean": "Mean",
    "std": "Std",
    "median": "Median",
    "min": "Min",
    "max": "Max",
    "iqr": "IQR",
    "p5-p95 range": "P5-P95 Range",
}


def natural_key(s):
    """Sort key that orders embedded numbers by value (M2 before M10), ignoring case."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def sort_by_ids(df, col="Ids"):
    """
    Natural-sort rows by the ID column (M2 before M10). The sort is stable, so rows
    sharing an ID keep their previous order (trials, tags, source file).
    """
    if col not in df.columns:
        return df
    return df.iloc[sorted(range(len(df)), key=lambda i: natural_key(df[col].iat[i]))].reset_index(drop=True)


def week_to_timepoint(weeks, start_week=4, interval=4):
    """Map a week number to a timepoint: start_week -> 1, start_week + interval -> 2, ...

    Returns (timepoint, aligned). aligned is False when the week is not on the protocol schedule.
    """
    offset = weeks - start_week
    return offset // interval + 1, offset % interval == 0


def parse_file_id(file_name, user_tags=None, start_week=4, interval=4):
    """
    Build the IDs of one data file from its name (shared by both statistics scripts and their UI previews).

    original_id:  name up to _out_ (or without the extension and a trailing _filtered), dates removed.
    base_id:      original_id without the trial number (_1, _01, ...).
    pure_base_id: base_id without tags, week (44W) and timepoint (T1) parts.
    Tags match whole _-separated parts, ignoring case, and may contain _ themselves (e.g. Sh_ERCC6).
    The tag value is the code as the user typed it. off_week is a week not on the schedule, else None.
    """
    parts = file_name.split("_")
    if "out" in parts:
        original_id = "_".join(parts[:parts.index("out")])
    else:
        original_id = re.sub(r"_?filtered$", "", os.path.splitext(file_name)[0], flags=re.I)
    # Drop date parts (e.g. _09.07.26 or _09-07-2026) before the trial regex, which would otherwise match "_09."
    original_id = re.sub(r"_\d{1,4}[.-]\d{1,2}[.-]\d{1,4}(?=_|$)", "", original_id)
    base_id = re.sub(r"_\d{1,2}(?=_|\.|$)", "", original_id, count=1)

    # Longest tags first, so Sh_ERCC6 wins over Sh
    tags, rest = {}, base_id
    for code in sorted(user_tags or {}, key=len, reverse=True):
        rest, found = re.subn(rf"(?:^|_){re.escape(code)}(?=_|$)", "", rest, count=1, flags=re.I)
        if found:
            tags.setdefault(user_tags[code], code)

    timepoint, off_week, clean_parts = None, None, []
    for p in filter(None, rest.split("_")):
        t_match = re.fullmatch(r"T(\d+)", p, re.I)
        week_match = re.fullmatch(r"(\d+)W", p, re.I)
        if t_match and timepoint is None:
            timepoint = int(t_match.group(1))
        elif week_match and timepoint is None:
            timepoint, aligned = week_to_timepoint(int(week_match.group(1)), start_week, interval)
            off_week = None if aligned else int(week_match.group(1))
        else:
            clean_parts.append(p)

    return {"original_id": original_id, "base_id": base_id, "pure_base_id": "_".join(clean_parts),
            "tags": tags, "timepoint": timepoint, "off_week": off_week}


def parse_removals(text):
    """Comma-separated text to remove from IDs -> list of non-empty pieces."""
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def strip_id_text(id_str, removals):
    """Remove each piece of text from an ID (literal, ignoring case) and tidy leftover underscores.
    An ID that would become empty is kept as it was."""
    out = id_str
    for text in removals:
        out = re.sub(re.escape(text), "", out, flags=re.I)
    return re.sub(r"_{2,}", "_", out).strip("_ ") or id_str


def preview_ids(folder, id_key, user_tags=None, removals=()):
    """Unique output IDs for the *filtered.xlsx files in folder, naturally sorted. Reads file names only."""
    names = [p for p in os.listdir(folder) if p.lower().endswith("filtered.xlsx") and not p.startswith("~$")]
    return sorted({strip_id_text(parse_file_id(n, user_tags)[id_key], removals) for n in names}, key=natural_key)
def ask_id_removals(folder, id_key, user_tags=None):
    """Show the IDs the files will get and let the user remove unwanted text from them."""
    removals = []
    while True:
        ids = preview_ids(folder, id_key, user_tags, removals)
        print(f"\nDetected IDs ({len(ids)}): {', '.join(ids)}")
        print(f"Text removed so far: {', '.join(removals) or 'none'}")
        text = input("Text to remove from IDs (comma-separated, 'reset' to undo, Enter to accept): ").strip()
        if not text:
            return removals
        removals = [] if text.lower() == 'reset' else removals + parse_removals(text)


def extract_data_from_excel(file_path):
    """
    WORKER FUNCTION (Runs in parallel)
    Opens a single Excel file, extracts the needed rows, and returns a dictionary.
    """
    file_name = os.path.basename(file_path)

    # Ignore temporary Excel lock files (e.g. ~$filename.xlsx)
    if file_name.startswith('~$') or not os.path.isfile(file_path):
        return {'error': None, 'skipped': True}

    if os.path.getsize(file_path) == 0:
        return {'error': f"[ERROR] File '{file_name}' is empty (0 bytes)."}

    df_filtered = None
    read_errors = []

    for engine_name in ['calamine', 'openpyxl', None]:
        try:
            df_filtered = pd.read_excel(file_path, sheet_name='Kinematics', header=None, engine=engine_name)
            break
        except Exception as err:
            read_errors.append(f"{engine_name or 'default'}: {err}")

    if df_filtered is None:
        return {'error': f"[ERROR] Error reading {file_name}: {'; '.join(read_errors)}"}

    ids = parse_file_id(file_name)

    # 1. Extract Header Row
    header_stats = ["Ids"] + df_filtered.iloc[0].iloc[1:].tolist()

    first_col = df_filtered.iloc[:, 0].astype(str).str.lower().str.strip()

    # 2. Extract Statistics (last matching row wins)
    extracted_stats = {}
    for search_term, sheet_name in STAT_SHEETS.items():
        found_rows = df_filtered[first_col == search_term]
        if not found_rows.empty:
            extracted_stats[sheet_name] = found_rows.iloc[-1].iloc[1:].tolist()

    # 3. Extract Time Duration
    duration_val = None
    found_duration_rows = df_filtered[first_col.str.contains("duration", na=False)]
    if not found_duration_rows.empty:
        duration_val = found_duration_rows.iloc[-1].iloc[1]

    print(f"[EXTRACT] Read data from: {file_name}", flush=True)

    return {
        'error': None,
        'skipped': False,
        'file_path': file_path,
        'original_id': ids['original_id'],
        'base_id': ids['base_id'],
        'header_stats': header_stats,
        'extracted_stats': extracted_stats,
        'duration_val': duration_val
    }


def main():
    # --- 1. GET INPUTS ---
    folder_input = input('Which folder has your filtered xlsx files? ').strip().strip('"\'')
    if not os.path.isdir(folder_input):
        print('[ERROR] Invalid path input.')
        return

    folder_output = input('In which folder do you want your excel file to be at: ').strip().strip('"\'')
    if folder_output == "":
        print("No input. Saving to same folder as your filtered excel files.")
        folder_output = folder_input
    elif not os.path.isdir(folder_output):
        print('[ERROR] Invalid path input.')
        return

    experiment_name = input('What experiment are these files from (footprint, beam, swimming, gridwalk)? ').strip()

    print("\n--- GROUPING CONFIGURATION ---")
    print("WARNING: To successfully group trials into a mean, your data files MUST have the exact same base name followed by different trial numbers (e.g., _1, _2, _3 or _01, _02, _03).")
    group_choice = input("Do you want to group the means according to the detected IDs? (y/n): ").strip().lower()
    should_group = group_choice in ['y', 'yes']
    file_name = input('Output file name (leave empty for default): ')
    removals = ask_id_removals(folder_input, 'base_id' if should_group else 'original_id')

    # --- 2. GET FILES ---
    file_paths = sorted([
        os.path.join(folder_input, p) for p in os.listdir(folder_input)
        if p.lower().endswith('filtered.xlsx') and not p.startswith('~$')
    ])
    if not file_paths:
        print(f"[WARNING] No '*filtered.xlsx' files found in '{folder_input}'.")
        return

    total_files = len(file_paths)
    print(f"[INFO] Found {total_files} files. Starting data extraction...")

    # --- PHASE 1: READ MULTIPLE FILES IN PARALLEL ---
    cores = os.cpu_count() or 4
    num_cores = max(1, min(total_files, cores - (2 if cores > 4 else 1)))
    print(f"[INFO] Using {num_cores} worker(s).", flush=True)

    with Pool(processes=num_cores) as pool:
        results = pool.map(extract_data_from_excel, file_paths)

    if should_group:
        print("Data extraction complete! Grouping trials and calculating means...\n", flush=True)
    else:
        print("Data extraction complete! Compiling data without grouping...\n", flush=True)

    # --- PHASE 2: WRITE SEQUENTIALLY TO ONE EXCEL FILE ---
    compiled_stats = {sheet: [] for sheet in STAT_SHEETS.values()}
    compiled_durations = []
    master_header = None

    for res in results:
        if res.get('skipped'):
            continue
        if res.get('error'):
            print(res['error'], flush=True)
            continue

        if master_header is None and res.get('header_stats'):
            master_header = res['header_stats']

        current_id = strip_id_text(res['base_id'] if should_group else res['original_id'], removals)

        for sheet_name, row_data in res['extracted_stats'].items():
            compiled_stats[sheet_name].append([current_id] + row_data)

        if res['duration_val'] is not None:
            compiled_durations.append([current_id, res['duration_val']])

    # Drop characters Windows forbids in file names and any typed .xlsx extension
    file_name = re.sub(r'\.xlsx$', '', re.sub(r'[\\/:*?"<>|]', '', file_name).strip(), flags=re.I)
    output_filename = f'{file_name or experiment_name.upper() + "_descriptive_statistics"}.xlsx'
    output_path = os.path.join(folder_output, output_filename)
    temp_path = os.path.join(folder_output, f"~${os.path.basename(output_path)}")

    try:
        with pd.ExcelWriter(temp_path, engine='xlsxwriter') as writer:
            for sheet_name, rows in compiled_stats.items():
                if rows:
                    df = pd.DataFrame(rows, columns=master_header)
                    numeric_cols = df.columns.drop('Ids')
                    df[numeric_cols] = df[numeric_cols].apply(pd.to_numeric, errors='coerce')

                    if should_group:
                        df = df.groupby('Ids', as_index=False)[numeric_cols].mean()

                    sort_by_ids(df).to_excel(writer, sheet_name=sheet_name, index=False)

            if compiled_durations:
                df_duration = pd.DataFrame(compiled_durations, columns=["Ids", "Time Duration"])
                df_duration['Time Duration'] = pd.to_numeric(df_duration['Time Duration'], errors='coerce')

                if should_group:
                    df_duration = df_duration.groupby('Ids', as_index=False).mean()

                sort_by_ids(df_duration).to_excel(writer, sheet_name="Time Duration", index=False)

        os.replace(temp_path, output_path)
        print(f"[SUCCESS] Data saved to: {output_path}", flush=True)

    except Exception:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
        raise


if __name__ == '__main__':
    freeze_support()
    print('Ctrl+C to terminate program at any time.\n')
    try:
        main()
    except KeyboardInterrupt:
        print('\nProgram terminated by user. Exiting function...')
