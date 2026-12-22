from pathlib import Path

from database_functions.client_db import create_table 
from database_functions.links_db import create_table_links
from database_functions.admin_db import create_admins_table, init_superadmin
from database_functions.feedback_db import create_feedback_table
from config import administrators


def create_dbs():
    Path("database").mkdir(exist_ok=True)
    create_table()
    create_table_links()
    create_admins_table()
    create_feedback_table()
    
    if administrators:
        superadmin_id = administrators[0]
        init_superadmin(superadmin_id)

