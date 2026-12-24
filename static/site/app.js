/* app.js - NTI demo application core
   Implements NTI global with data persistence, auth, courses, enrollments,
   and UI helpers (toast, layout rendering, escape).
   No external dependencies.
*/

(function () {
  // ---------- Utility ----------
  function safeParse(json, fallback) {
    try { return JSON.parse(json); } catch (e) { return fallback; }
  }
  function save(key, data) {
    localStorage.setItem(key, JSON.stringify(data));
  }
  function load(key, fallback) {
    return safeParse(localStorage.getItem(key), fallback);
  }
  function escapeHtml(str) {
    var div = document.createElement('div');
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
  }

  // ---------- Data ----------
  const STORAGE_KEYS = {
    COURSES: 'nti_courses',
    USERS: 'nti_users',
    ENROLLMENTS: 'nti_enrollments',
    CURRENT: 'nti_current_user'
  };

  // Initialize sample courses if none exist
  if (!localStorage.getItem(STORAGE_KEYS.COURSES)) {
    const sampleCourses = [
      { id: 'c1', title: 'Intro to Programming', track: 'Software', level: 'Beginner', hours: 40, icon: '💻', summary: 'Learn basics of coding with Python.' },
      { id: 'c2', title: 'Web Development', track: 'Software', level: 'Intermediate', hours: 60, icon: '🌐', summary: 'Build modern web apps using HTML, CSS, JS.' },
      { id: 'c3', title: 'Data Analysis', track: 'Data', level: 'Beginner', hours: 45, icon: '📊', summary: 'Analyze data with Excel and Python pandas.' },
      { id: 'c4', title: 'Cybersecurity Fundamentals', track: 'Security', level: 'Beginner', hours: 35, icon: '🔐', summary: 'Understand core concepts of protecting systems.' },
      { id: 'c5', title: 'Machine Learning Basics', track: 'AI', level: 'Advanced', hours: 80, icon: '🤖', summary: 'Intro to ML algorithms and model building.' },
      { id: 'c6', title: 'Project Management', track: 'Management', level: 'Intermediate', hours: 30, icon: '📈', summary: 'Manage projects with Agile and Scrum.' }
    ];
    save(STORAGE_KEYS.COURSES, sampleCourses);
  }

  // Demo user accounts
  if (!localStorage.getItem(STORAGE_KEYS.USERS)) {
    const demoUsers = [
      { name: 'Student Demo', email: 'student@nti.demo', password: 'demo123', role: 'student' },
      { name: 'Admin Demo', email: 'admin@nti.demo', password: 'demo123', role: 'admin' }
    ];
    save(STORAGE_KEYS.USERS, demoUsers);
  }

  // ---------- NTI Object ----------
  const NTI = {
    // ----- Courses -----
    getCourses: function () {
      return load(STORAGE_KEYS.COURSES, []);
    },
    addCourse: function (course) {
      if (!course.title || !course.track) return null;
      const courses = this.getCourses();
      const id = 'c' + (Date.now() + Math.random()).toString(36);
      const newCourse = Object.assign({ id }, course);
      courses.push(newCourse);
      save(STORAGE_KEYS.COURSES, courses);
      return newCourse;
    },
    removeCourse: function (id) {
      let courses = this.getCourses();
      const before = courses.length;
      courses = courses.filter(c => c.id !== id);
      if (courses.length === before) return false;
      save(STORAGE_KEYS.COURSES, courses);
      return true;
    },

    // ----- Auth -----
    login: function (email, password) {
      const users = load(STORAGE_KEYS.USERS, []);
      const user = users.find(u => u.email === email && u.password === password);
      if (user) {
        const { password: pw, ...safe } = user;
        save(STORAGE_KEYS.CURRENT, safe);
        return safe;
      }
      return null;
    },
    logout: function () {
      localStorage.removeItem(STORAGE_KEYS.CURRENT);
    },
    currentUser: function () {
      return load(STORAGE_KEYS.CURRENT, null);
    },
    requireRole: function (role) {
      const user = this.currentUser();
      if (!user || user.role !== role) {
        window.location.href = 'login.html';
        return null;
      }
      return user;
    },

    // ----- Enrollments -----
    enroll: function (courseId) {
      const user = this.currentUser();
      if (!user) return { ok: false, message: 'Not logged in' };
      const enrollments = load(STORAGE_KEYS.ENROLLMENTS, []);
      const exists = enrollments.some(e => e.email === user.email && e.courseId === courseId);
      if (exists) return { ok: false, message: 'Already enrolled' };
      enrollments.push({
        email: user.email,
        name: user.name,
        courseId,
        status: 'pending',
        progress: 0
      });
      save(STORAGE_KEYS.ENROLLMENTS, enrollments);
      return { ok: true, message: 'Enrollment request sent' };
    },
    getEnrollments: function (email) {
      const enrollments = load(STORAGE_KEYS.ENROLLMENTS, []);
      if (email) return enrollments.filter(e => e.email === email);
      return enrollments;
    },
    setStatus: function (email, courseId, status) {
      const valid = ['pending', 'approved', 'rejected'];
      if (!valid.includes(status)) return false;
      const enrollments = load(STORAGE_KEYS.ENROLLMENTS, []);
      let changed = false;
      enrollments.forEach(e => {
        if (e.email === email && e.courseId === courseId) {
          e.status = status;
          if (status !== 'approved') e.progress = 0;
          changed = true;
        }
      });
      if (changed) save(STORAGE_KEYS.ENROLLMENTS, enrollments);
      return changed;
    },

    // ----- UI Helpers -----
    toast: function (msg) {
      const toast = document.getElementById('toast');
      if (!toast) return;
      toast.textContent = msg;
      toast.classList.add('show');
      setTimeout(() => toast.classList.remove('show'), 3000);
    },
    escape: escapeHtml,
    renderLayout: function (activeFile) {
      // Navbar
      const nav = document.getElementById('navbar');
      if (nav) {
        const user = this.currentUser();
        const links = [
          { href: 'index.html', text: 'Home' },
          { href: 'courses.html', text: 'Courses' }
        ];
        if (user) {
          if (user.role === 'student') links.push({ href: 'student.html', text: 'My Dashboard' });
          if (user.role === 'admin') links.push({ href: 'admin.html', text: 'Admin' });
          links.push({ href: '#', text: 'Logout', onclick: 'NTI.logout();location.reload();' });
        } else {
          links.push({ href: 'login.html', text: 'Login' });
        }
        let html = '<nav class="navbar"><ul class="nav-links">';
        links.forEach(l => {
          if (l.onclick) {
            html += `<li><a href="${l.href}" onclick="${l.onclick}">${this.escape(l.text)}</a></li>`;
          } else {
            html += `<li><a href="${l.href}">${this.escape(l.text)}</a></li>`;
          }
        });
        html += '</ul></nav>';
        nav.innerHTML = html;
      }

      // Footer
      const foot = document.getElementById('footer');
      if (foot) {
        foot.innerHTML = '<div class="footer">Demo training project - not the official NTI website</div>';
      }

      // Toast container (once)
      if (!document.getElementById('toast')) {
        const toastDiv = document.createElement('div');
        toastDiv.id = 'toast';
        toastDiv.className = 'toast';
        document.body.appendChild(toastDiv);
      }
    }
  };

  // Expose globally
  window.NTI = NTI;
})();
