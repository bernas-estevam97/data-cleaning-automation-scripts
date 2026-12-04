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


def sort_by_ids(df, col="Ids"):
    """Natural-sort rows by the ID column (M2 before M10). Stable, so rows sharing an ID keep their order."""
    if col not in df.columns:
        return df
    def key(i):
        return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(df[col].iat[i]))]
    return df.iloc[sorted(range(len(df)), key=key)].reset_index(drop=True)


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

    parts = file_name.split("_")
    file_id_split = "_".join(parts[:parts.index("out")]) if "out" in parts else file_name
    # Drop date parts (e.g. _09.07.26 or _09-07-2026) before the trial regex, which would otherwise match "_09."
    file_id_split = re.sub(r'_\d{1,4}[.-]\d{1,2}[.-]\d{1,4}(?=_|$)', '', file_id_split)

    # Remove the trial number (_1, _01, ...) to get the subject ID used for grouping
    base_id = re.sub(r'_\d{1,2}(?=_|\.|$)', '', file_id_split, count=1)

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
        'original_id': file_id_split,
        'base_id': base_id,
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

        current_id = res['base_id'] if should_group else res['original_id']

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
