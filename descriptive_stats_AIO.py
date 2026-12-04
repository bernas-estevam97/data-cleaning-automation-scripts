"""Terminal edition of src/desc_analysis_aio.py. Keep both in sync."""
import os
import re
import sys
import numpy as np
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


def sort_by_ids(df, col="Ids"):
    """Natural-sort rows by the ID column (M2 before M10). Stable, so rows sharing an ID keep their order."""
    if col not in df.columns:
        return df
    def key(i):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(df[col].iat[i]))]
    return df.iloc[sorted(range(len(df)), key=key)].reset_index(drop=True)


def week_to_timepoint(weeks, start_week=4, interval=4):
    """Map a week number to a timepoint: start_week -> 1, start_week + interval -> 2, ...

    Returns (timepoint, aligned). aligned is False when the week is not on the protocol schedule.
    """
    offset = weeks - start_week
    return offset // interval + 1, offset % interval == 0


def extract_data_from_excel(file_path, user_tags, start_week=4, interval=4):
    """
    WORKER FUNCTION (Runs in parallel)
    Opens a single Excel file, extracts rows, and parses tags dynamically.
    """
    file_id = os.path.basename(file_path)

    # Ignore temporary Excel lock files (e.g. ~$filename.xlsx)
    if file_id.startswith('~$') or not os.path.isfile(file_path):
        return {'error': None, 'skipped': True}

    if os.path.getsize(file_path) == 0:
        return {'error': f"[ERROR] File '{file_id}' is empty (0 bytes)."}

    df_filtered = None
    read_errors = []

    for engine_name in ['calamine', 'openpyxl', None]:
        try:
            df_filtered = pd.read_excel(file_path, sheet_name='Kinematics', header=None, engine=engine_name)
            break
        except Exception as err:
            read_errors.append(f"{engine_name or 'default'}: {err}")

    if df_filtered is None:
        return {'error': f"[ERROR] Error reading {file_id}: {'; '.join(read_errors)}"}

    parts = file_id.split("_")
    file_id_split = "_".join(parts[:parts.index("out")]) if "out" in parts else file_id
    # Drop date parts (e.g. _09.07.26 or _09-07-2026) before the trial regex, which would otherwise match "_09."
    file_id_split = re.sub(r'_\d{1,4}[.-]\d{1,2}[.-]\d{1,4}(?=_|$)', '', file_id_split)

    # 1. Apply trial number removal for subject base_id
    cleaned_id_str = re.sub(r'_\d{1,2}(?=_|\.|$)', '', file_id_split, count=1)

    # 2. Extract Tags Dynamically based on user input.
    # Tag meaning is the output column name, the tag code is the cell value (e.g. F -> Gender gives Gender = F).
    # Week parts (e.g. 44W) become Timepoint via the protocol schedule (default start 4W, every 4W: 44W -> 11).
    # Timepoint parts (e.g. T1) are already timepoints: T1 is the first timepoint week, T2 the next, ...
    found_tags = {}
    timepoint = None
    clean_parts = []

    user_tags_upper = {k.upper(): v for k, v in user_tags.items()}

    for p in cleaned_id_str.split("_"):
        p_upper = p.upper()
        week_match = re.fullmatch(r'(\d+)W', p_upper)
        t_match = re.fullmatch(r'T(\d+)', p_upper)
        if t_match and timepoint is None:
            timepoint = int(t_match.group(1))
        elif week_match and timepoint is None:
            weeks = int(week_match.group(1))
            timepoint, aligned = week_to_timepoint(weeks, start_week, interval)
            if not aligned:
                print(f"[WARNING] {file_id}: {weeks}W is not on the schedule (start {start_week}W, every {interval}W). Using Timepoint {timepoint}.", flush=True)
        elif p_upper in user_tags_upper:
            found_tags[user_tags_upper[p_upper]] = p_upper
        else:
            clean_parts.append(p)

    pure_base_id = "_".join(clean_parts)

    # 3. Extract Header Row
    header_stats = ["Ids"] + df_filtered.iloc[0].iloc[1:].tolist()

    first_col = df_filtered.iloc[:, 0].astype(str).str.lower().str.strip()

    # 4. Extract Statistics (last matching row wins)
    extracted_stats = {}
    for search_term, sheet_name in STAT_SHEETS.items():
        found_rows = df_filtered[first_col == search_term]
        if not found_rows.empty:
            extracted_stats[sheet_name] = found_rows.iloc[-1].iloc[1:].tolist()

    # 5. Extract Time Duration
    duration_val = None
    found_duration_rows = df_filtered[first_col.str.contains("duration", na=False)]
    if not found_duration_rows.empty:
        duration_val = found_duration_rows.iloc[-1].iloc[1]

    print(f"[EXTRACT] Read data from: {file_id}", flush=True)

    return {
        'error': None,
        'skipped': False,
        'file_path': file_path,
        'original_id': file_id_split,
        'pure_base_id': pure_base_id,
        'tags': found_tags,
        'timepoint': timepoint,
        'header_stats': header_stats,
        'extracted_stats': extracted_stats,
        'duration_val': duration_val
    }


def worker_wrapper(args):
    """Helper wrapper for pool.map to pass multiple arguments."""
    return extract_data_from_excel(*args)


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

    print("\n--- DYNAMIC TAG CONFIGURATION ---")
    print("Enter filename tags and the column they go into (e.g. Tag: F -> Column: Gender). Enter 'done' when finished.")
    print("Week tags (e.g. 44W) and timepoint tags (e.g. T1) are detected automatically, do not add them here.")
    user_tags = {}
    while True:
        code = input("Tag (or 'done'): ").strip()
        if code.lower() == 'done':
            break
        meaning = input(f"Column for tag '{code}': ").strip()
        if code and meaning:
            user_tags[code] = meaning

    print("\n--- GROUPING CONFIGURATION ---")
    group_choice = input("Do you want to group the means according to Detected IDs & Tags? (y/n): ").strip().lower()
    should_group = group_choice in ['y', 'yes']

    print("\n--- TIMEPOINT CONFIGURATION ---")
    print("T1 = first timepoint week. Week tags (e.g. 44W) are mapped with the schedule below.")
    try:
        start_week = int(input("First timepoint week (default 4): ").strip() or 4)
        interval = int(input("Weeks between timepoints (default 4): ").strip() or 4)
    except ValueError:
        print('[ERROR] Weeks must be whole numbers.')
        return
    if interval < 1:
        print("[ERROR] Interval between timepoints must be at least 1 week.")
        return

    file_name = input('Output file name (leave empty for default): ')

    # --- 2. GET FILES ---
    file_paths = sorted([
        os.path.join(folder_input, p) for p in os.listdir(folder_input)
        if p.lower().endswith('filtered.xlsx') and not p.startswith('~$')
    ])
    if not file_paths:
        print(f"[WARNING] No '*filtered.xlsx' files found in '{folder_input}'.")
        return

    total_files = len(file_paths)
    print(f"[INFO] Found {total_files} files. Starting AIO data extraction...")

    tasks = [(fp, user_tags, start_week, interval) for fp in file_paths]

    # --- PHASE 1: READ MULTIPLE FILES IN PARALLEL ---
    cores = os.cpu_count() or 4
    num_cores = max(1, min(total_files, cores - (2 if cores > 4 else 1)))
    print(f"[INFO] Using {num_cores} worker(s).", flush=True)

    with Pool(processes=num_cores) as pool:
        results = pool.map(worker_wrapper, tasks)

    if should_group:
        print("Data extraction complete! Grouping trials by Subject ID and Identified Tags...\n", flush=True)
    else:
        print("Data extraction complete! Compiling data without grouping...\n", flush=True)

    # Determine dynamic tag column headers
    tag_headers = list(dict.fromkeys(user_tags.values()))
    if any(r.get('timepoint') is not None for r in results):
        tag_headers.append("Timepoint")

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
            master_header = ["Ids"] + tag_headers + res['header_stats'][1:]

        current_id = res['pure_base_id'] if should_group else res['original_id']
        current_tags = {**res['tags'], "Timepoint": res['timepoint']}

        # Align tag values to match master tag_headers
        tag_values_row = [current_tags.get(th, np.nan) for th in tag_headers]

        for sheet_name, row_data in res['extracted_stats'].items():
            compiled_stats[sheet_name].append([current_id] + tag_values_row + row_data)

        if res['duration_val'] is not None:
            compiled_durations.append([current_id] + tag_values_row + [res['duration_val']])

    # Drop characters Windows forbids in file names and any typed .xlsx extension
    file_name = re.sub(r'\.xlsx$', '', re.sub(r'[\\/:*?"<>|]', '', file_name).strip(), flags=re.I)
    output_filename = f'{file_name or experiment_name.upper() + "_AIO_descriptive_statistics"}.xlsx'
    output_path = os.path.join(folder_output, output_filename)
    temp_path = os.path.join(folder_output, f"~${os.path.basename(output_path)}")

    group_cols = ["Ids"] + tag_headers

    try:
        with pd.ExcelWriter(temp_path, engine='xlsxwriter') as writer:
            for sheet_name, rows in compiled_stats.items():
                if rows:
                    df = pd.DataFrame(rows, columns=master_header)
                    numeric_cols = [c for c in df.columns if c not in group_cols]
                    df[numeric_cols] = df[numeric_cols].apply(pd.to_numeric, errors='coerce')

                    if should_group:
                        df = df.groupby(group_cols, as_index=False, dropna=False)[numeric_cols].mean()

                    sort_by_ids(df).to_excel(writer, sheet_name=sheet_name, index=False)

            if compiled_durations:
                df_duration = pd.DataFrame(compiled_durations, columns=group_cols + ["Time Duration"])
                df_duration['Time Duration'] = pd.to_numeric(df_duration['Time Duration'], errors='coerce')

                if should_group:
                    df_duration = df_duration.groupby(group_cols, as_index=False, dropna=False).mean()

                sort_by_ids(df_duration).to_excel(writer, sheet_name="Time Duration", index=False)

        os.replace(temp_path, output_path)
        print(f"[SUCCESS] AIO Data saved to: {output_path}", flush=True)

    except Exception:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass
        raise


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        assert week_to_timepoint(44) == (11, True)       # legacy default: 44W -> 11
        assert week_to_timepoint(4) == (1, True)
        assert week_to_timepoint(2, 2, 3) == (1, True)   # start 2W, every 3W
        assert week_to_timepoint(8, 2, 3) == (3, True)
        assert week_to_timepoint(9, 2, 3) == (3, False)  # off schedule
        assert week_to_timepoint(0, 3, 4) == (0, False)  # before first timepoint
        print("selftest ok")
        sys.exit(0)
    freeze_support()
    print('Ctrl+C to terminate program at any time.\n')
    try:
        main()
    except KeyboardInterrupt:
        print('\nProgram terminated by user. Exiting function...')
