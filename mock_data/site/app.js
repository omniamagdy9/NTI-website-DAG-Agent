// Shared logic. Demo only: accounts live in the browser, there is no server.
window.NTI = (() => {
  const USERS = [
    { name: "Mariam Adel", email: "student@nti.demo", role: "student", password: "demo123" },
    { name: "Program Admin", email: "admin@nti.demo", role: "admin", password: "demo123" },
  ];
  const COURSES = [
    { id: "agentic-ai", title: "Agentic AI Systems", track: "AI", level: "Advanced", hours: 120, icon: "🤖", summary: "Design agents that plan, use tools and work as a team with LangGraph." },
    { id: "ml-foundations", title: "Machine Learning Foundations", track: "AI", level: "Beginner", hours: 80, icon: "📈", summary: "From clean data to a first trained and evaluated model in Python." },
    { id: "network-admin", title: "Network Administration", track: "Networks", level: "Beginner", hours: 90, icon: "🌐", summary: "Addressing, switching and routing, practised on real topologies." },
    { id: "5g", title: "5G Mobile Networks", track: "Networks", level: "Advanced", hours: 60, icon: "📡", summary: "Radio access, core network and planning for modern mobile systems." },
    { id: "soc-analyst", title: "SOC Analyst", track: "Cybersecurity", level: "Intermediate", hours: 100, icon: "🛡️", summary: "Read logs, triage alerts and respond to incidents step by step." },
    { id: "full-stack", title: "Full Stack Web", track: "Software", level: "Intermediate", hours: 110, icon: "💻", summary: "Build, test and ship a complete web application with an API." },
  ];
  const ENROLLMENTS = [
    { email: "student@nti.demo", name: "Mariam Adel", courseId: "ml-foundations", status: "approved", progress: 65 },
    { email: "omar@nti.demo", name: "Omar Hany", courseId: "network-admin", status: "pending", progress: 0 },
    { email: "salma@nti.demo", name: "Salma Nabil", courseId: "soc-analyst", status: "pending", progress: 0 },
  ];

  const read = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem("nti." + key)) ?? fallback; } catch { return fallback; }
  };
  const write = (key, value) => localStorage.setItem("nti." + key, JSON.stringify(value));

  const escape = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const getCourses = () => read("courses", COURSES);
  function addCourse(data) {
    const course = { ...data, id: "c" + Date.now(), hours: Number(data.hours), icon: data.icon || "📘" };
    write("courses", [...getCourses(), course]);
    return course;
  }
  function removeCourse(id) {
    write("courses", getCourses().filter((c) => c.id !== id));
    write("enrollments", getEnrollments().filter((e) => e.courseId !== id));
  }

  const currentUser = () => read("user", null);
  function login(email, password) {
    const found = USERS.find((u) => u.email === email.trim().toLowerCase() && u.password === password);
    if (!found) return null;
    const user = { name: found.name, email: found.email, role: found.role };
    write("user", user);
    return user;
  }
  function logout() {
    localStorage.removeItem("nti.user");
    location.href = "index.html";
  }
  function requireRole(role) {
    const user = currentUser();
    if (user && user.role === role) return user;
    location.replace("login.html");
    return null;
  }

  function getEnrollments(email) {
    const all = read("enrollments", ENROLLMENTS);
    return email ? all.filter((e) => e.email === email) : all;
  }
  function enroll(courseId) {
    const user = currentUser();
    if (!user || user.role !== "student") return { ok: false, message: "Log in as a student to enroll." };
    if (getEnrollments(user.email).some((e) => e.courseId === courseId)) return { ok: false, message: "You already asked to join this course." };
    write("enrollments", [...getEnrollments(), { email: user.email, name: user.name, courseId, status: "pending", progress: 0 }]);
    return { ok: true, message: "Request sent. An admin will review it." };
  }
  function setStatus(email, courseId, status) {
    write("enrollments", getEnrollments().map((e) => (e.email === email && e.courseId === courseId ? { ...e, status } : e)));
  }

  function renderLayout(active) {
    const user = currentUser();
    const links = [["index.html", "Home"], ["courses.html", "Courses"]];
    if (user) links.push(user.role === "admin" ? ["admin.html", "Admin"] : ["student.html", "My learning"]);
    const nav = document.getElementById("navbar");
    nav.className = "navbar";
    nav.innerHTML = `<div class="container"><a class="brand" href="index.html">🎓 NTI Training</a><nav class="nav-links" aria-label="Main">
      ${links.map(([href, text]) => `<a href="${href}" ${href === active ? 'class="active" aria-current="page"' : ""}>${text}</a>`).join("")}
      ${user ? '<button class="btn btn-outline btn-small" id="logout">Log out</button>' : '<a class="btn btn-primary btn-small" href="login.html">Log in</a>'}</nav></div>`;
    document.getElementById("logout")?.addEventListener("click", logout);
    const footer = document.getElementById("footer");
    footer.className = "footer";
    footer.innerHTML = '<div class="container"><p>Demo training project - not the official NTI website. Courses and people are sample data.</p></div>';
  }
  function toast(message) {
    let box = document.querySelector(".toast");
    if (!box) {
      box = document.createElement("div");
      box.className = "toast";
      box.setAttribute("role", "status");
      document.body.append(box);
      box.offsetHeight; // start the transition from the hidden state
    }
    box.textContent = message;
    box.classList.add("show");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => box.classList.remove("show"), 2600);
  }

  return { getCourses, addCourse, removeCourse, login, logout, currentUser, requireRole, enroll, getEnrollments, setStatus, renderLayout, toast, escape };
})();
